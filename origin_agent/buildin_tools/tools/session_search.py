"""Read a range of conversation messages from a single session."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from abstract.tools.tool import BaseToolSet, ToolHandlerResult, TypedTool, TypedToolExecution, tool_error, tool_result
from entity.constant import SESSION_READ_MAX_SPAN
from entity.history_type import AssistantReplyMessage, UserMessage
from entity.puretype import ToolDangerLevel
from interface.session_metadata_service import ISessionMetadataService
from interface.session_manager import ISessionManager
from llm_clients.message_view import message_suffixes
from system.lifecycle import requires_lifecycle_propagation
from util.message_content import message_to_plain_text
from util.tool_results import output_from_data

if TYPE_CHECKING:
    from system.session_store import SessionStore

logger = logging.getLogger(__name__)


def _extract_content_with_suffix(msg: UserMessage | AssistantReplyMessage) -> str:
    text = message_to_plain_text(msg)
    if isinstance(msg, UserMessage):
        fixed, dynamic = message_suffixes(msg)
        text += fixed + dynamic
    return text


def _get_session_store() -> SessionStore:
    """通过会话元数据服务获取 SessionStore，不重复推导存储目录。"""
    from system.application import Application

    return Application.current().get_system(ISessionMetadataService).session_store


def _handle_read_session(args: dict[str, Any], session_manager: ISessionManager) -> dict:
    """精准读取指定会话的区间消息。"""
    session_id: str = str(args.get("session_id", "")).strip()
    start_index = args.get("start_index")
    end_index = args.get("end_index")

    if not session_id:
        return tool_error("'session_id' is required")
    if type(start_index) is not int or start_index < 0:
        return tool_error("'start_index' must be a non-negative integer")
    if type(end_index) is not int or end_index < start_index:
        return tool_error("'end_index' must be an integer greater than or equal to 'start_index'")
    effective_end_index = min(end_index, start_index + SESSION_READ_MAX_SPAN)

    if session_manager.get(session_id) is None:
        return tool_error(f"Session not found: {session_id}")
    if session_manager.is_session_deleting(session_id):
        return tool_error(f"Session is being deleted: {session_id}")

    loaded = session_manager.get_loop(session_id)
    if loaded is not None:
        if loaded.loop.session_id != session_id:
            return tool_error(f"Session is rotating or its loaded Loop no longer matches: {session_id}")
        history = loaded.loop.history
    else:
        session_store = _get_session_store()
        try:
            history = session_store.read_history(session_id)
        except Exception as exc:
            if requires_lifecycle_propagation(exc):
                raise
            logger.exception("Failed to read history for session=%s", session_id)
            return tool_error(f"Failed to load history: {exc}")
        if history is None:
            return tool_error(f"Session history not found: {session_id}")

    conv_msgs = [
        message for message in history.iter_messages()
        if isinstance(message, (UserMessage, AssistantReplyMessage))
    ]
    total = len(conv_msgs)

    end = min(effective_end_index, total)
    messages: list[dict] = []
    for i in range(start_index, end):
        msg = conv_msgs[i]
        content_text = _extract_content_with_suffix(msg)
        if not content_text:
            continue
        messages.append({
            "index": i,
            "role": msg.role.value,
            "character_name": msg.character_name,
            "content": content_text,
        })

    result = tool_result(
        session_id=session_id,
        start_index=start_index,
        end_index=effective_end_index,
        messages=messages,
        total_conversation_messages=total,
    )
    if effective_end_index < end_index:
        result["_note"] = (
            f"Requested range [{start_index}, {end_index}) exceeds the limit of "
            f"{SESSION_READ_MAX_SPAN} message positions. "
            f"The exclusive end was reduced to {effective_end_index}."
        )
    return result


_READ_SESSION_SCHEMA = {
    "description": (
        """Read a range of messages from a specific session by index.

## Prerequisites
The session management system must be initialized. The target main session must exist in the session index.

## Effect
Reads user and assistant messages in `[start_index, end_index)` and omits entries whose final `content` is an empty string. Returns the target conversation projection without filtering by the calling character. This safe core tool is available according to the session's loaded toolsets and general tool rules, including eligible sub-sessions and temporary Agents.

## Returns
```json
{
  "session_id": "<id>",
  "start_index": 5,
  "end_index": 7,
  "messages": [
    {"index": 5, "role": "user", "character_name": "User", "content": "..."},
    {"index": 6, "role": "assistant", "character_name": "Agent", "content": "..."}
  ],
  "total_conversation_messages": 42
}
```
Only user and assistant messages are included. Tool calls and system prompts are excluded.
`total_conversation_messages` counts the conversation messages before empty entries are omitted. Returned indices are not renumbered. The returned `end_index` is the exclusive bound after applying the span limit, independent of the session length. Use it as the next `start_index` when continuing, if it is less than `total_conversation_messages`.

## When to Use
- Reading a specific portion of a session's conversation when its ID and message range are known.
- Browsing a session's history sequentially by sliding the index window.
- Getting the full message count of a session by checking `total_conversation_messages`.

## Side Effects
Uses the authoritative in-memory History of a loaded session; otherwise reads the indexed session's History from disk. Does not create a Loop or force a History flush. A cold read synchronously loads the History and may cause a delay; the range limit bounds returned message positions, not the disk read size.

## Notes
- Both bounds are required and use 0-based positions in the user and assistant message sequence.
"""
        f"- Ranges spanning more than {SESSION_READ_MAX_SPAN} message positions are shortened to that limit and return a `_note` explaining the adjustment.\n"
        """- Positions beyond the end of the session produce no entries."""
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "session_id": {
                "type": "string",
                "description": "The target session ID. Required.",
            },
            "start_index": {
                "type": "integer",
                "minimum": 0,
                "description": "The inclusive starting index in the conversation message sequence.",
            },
            "end_index": {
                "type": "integer",
                "minimum": 0,
                "description": "The exclusive ending index in the conversation message sequence.",
            },
        },
        "required": ["session_id", "start_index", "end_index"],
    },
}


class ReadSessionTool(TypedTool[None]):
    """精准读取指定会话的区间消息。"""

    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="ReadSession",
            toolset="core",
            schema=_READ_SESSION_SCHEMA,
            is_async=True,
            danger_level=ToolDangerLevel.safe,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        session_manager = execution.context.app.get_system(ISessionManager)
        return ToolHandlerResult[None](output=output_from_data(
            _handle_read_session(execution.arguments, session_manager),
        ))


TOOLSET = BaseToolSet(name="core", tools=(ReadSessionTool(),))
