"""GetSessionMeta — read-only metadata for the calling Agent's own session."""

from __future__ import annotations

from abstract.tools.tool import (
    BaseToolSet,
    ToolHandlerResult,
    TypedTool,
    TypedToolExecution,
    tool_result,
)
from entity.puretype import ToolAvailability, ToolDangerLevel
from entry.base_agent_loop import IMainSessionLoop
from entry.context_budget import effective_context_limit
from interface.frontend_sink import IFrontendSink
from interface.session_manager import ISessionManager
from util.tool_results import error_output, output_from_data


_GET_SESSION_META_SCHEMA = {
    "description": """Read current session metadata from the calling Agent's perspective: session ID, title, character name, approval mode, frontend connection state, context usage, and context limit.

## Returns
```json
{
  "success": true,
  "session_id": "<id>",
  "title": "<title>",
  "character_name": "<current Agent role>",
  "approval_mode": "manual",
  "frontend_connected": true,
  "context_usage": {
    "prompt_tokens": 12345,
    "max_context_tokens": 256000,
    "remaining_tokens": 243655,
    "model": "<model>"
  },
  "context_limit_mode": "rotate"
}
```

## Fields
- `approval_mode`: the session-wide approval mode: `manual`, `handsfree`, or `yolo`.
- `frontend_connected`: whether this session currently has a connected frontend WebSocket. This is a connection state, not proof that the user is actively watching. Outside YOLO mode, critical operations such as `CompressHistory` and `CompressToolChains` require user confirmation through this connected frontend.
- `context_usage.prompt_tokens`: the latest completed model-request measurement for `character_name`, or null when no valid measurement exists (for example, before the first completed request or immediately after compression). It is not live: messages and tool results committed after that measured request are not included until the next request completes with usage.
- `context_usage.max_context_tokens`: the effective context limit from the Profile fixed for the current request. A configured value of 0 falls back to the default Profile limit. Null means the current request has no Profile.
- `context_usage.remaining_tokens`: `max_context_tokens - prompt_tokens`, or null when either value is unknown. It can be negative if the configured limit was lowered below the latest measurement.
- `context_limit_mode`: automatic handling when context runs over its limit. `rotate` creates a continuation session with a new ID; `compress` compresses history in place. The Colloquy session is fixed to `compress`.

## When to Use
- Before deciding whether to compress conversation history or tool chains: compare remaining capacity with the expected size of your next work instead of assuming a fixed used percentage. A small window is not urgent at a low fixed percentage, and a large window can still be exhausted by one large read or tool chain.
- Before proactively calling critical compression tools outside YOLO mode: check `approval_mode` and `frontend_connected` so confirmation is not initiated without a connected frontend.

Read-only; this tool has no side effects.
""",
    "parameters": {
        "type": "object",
        "properties": {},
    },
}


class GetSessionMetaTool(TypedTool[None]):
    def __init__(self) -> None:
        super().__init__(
            state_type=type(None),
            name="GetSessionMeta",
            toolset="core",
            schema=_GET_SESSION_META_SCHEMA,
            is_async=True,
            danger_level=ToolDangerLevel.safe,
            availability=ToolAvailability.MAIN | ToolAvailability.MULTI_AGENT,
        )

    async def handle(self, execution: TypedToolExecution[None]) -> ToolHandlerResult[None]:
        from system.approval import get_approval_mode

        context = execution.context
        loop = context.loop
        if not isinstance(loop, IMainSessionLoop):
            raise TypeError("GetSessionMeta requires a main-session Loop")

        session_id = context.session_id
        session_manager = context.app.get_system(ISessionManager)
        info = session_manager.get(session_id)
        if info is None:
            return ToolHandlerResult[None](output=error_output(
                f"Session metadata unavailable for session: {session_id}",
            ))

        character_name = context.character_name or loop.current_character_agent
        measured = loop.get_usage_snapshot().agents.get(character_name)
        profile = context.llm_profile
        if profile is not None:
            max_context_tokens: int | None = effective_context_limit(profile)
            model: str | None = profile.model
        else:
            max_context_tokens = None
            model = None
        prompt_tokens = measured.prompt_tokens if measured is not None else None
        remaining_tokens = (
            max_context_tokens - prompt_tokens
            if max_context_tokens is not None and prompt_tokens is not None
            else None
        )
        frontend_connected = (
            context.app.get_system(IFrontendSink).get_ws(session_id) is not None
        )

        return ToolHandlerResult[None](output=output_from_data(tool_result(
            success=True,
            session_id=session_id,
            title=info.title,
            character_name=character_name,
            approval_mode=get_approval_mode(session_id).value,
            frontend_connected=frontend_connected,
            context_usage={
                "prompt_tokens": prompt_tokens,
                "max_context_tokens": max_context_tokens,
                "remaining_tokens": remaining_tokens,
                "model": model,
            },
            context_limit_mode=session_manager.get_context_limit_state(session_id).mode.value,
        )))


TOOLSET = BaseToolSet(
    name="core",
    tools=(GetSessionMetaTool(),),
)
