"""Project History to plain text and generate a session summary."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import TYPE_CHECKING

from entity.constant import (
    INHERIT_LAST_ROUNDS, META_EXTRACTOR_CHARACTER, SUMMARY_INPUT_MAX_CHARS, TOOL_RESULT_PREVIEW_CHARS,
)
from entity.history_type import (
    AssistantReplyMessage, History, HistoryMessage, ReplyToolCallPart, SystemPromptMessage,
    SystemStatusMessage, ToolResultMessage, UserMessage,
)
from system.templates import read_template
from util.message_content import message_to_plain_text, text_content_blocks

if TYPE_CHECKING:
    from abstract.llm.client import BaseLLMClient


def tool_call_arguments_text(call: ReplyToolCallPart) -> str:
    """Serialize formal arguments while preserving an argument string verbatim."""
    if isinstance(call.arguments, str):
        return call.arguments
    return json.dumps(call.arguments, ensure_ascii=False, allow_nan=False)


def _content_to_text(message: HistoryMessage) -> str:
    """Project the presented message body without media payloads or reasoning credentials."""
    return message_to_plain_text(message)


def messages_to_text(messages: Sequence[HistoryMessage]) -> str:
    """Render conversation and tools as plain text without including system messages."""
    lines: list[str] = []
    for message in messages:
        if isinstance(message, (SystemPromptMessage, SystemStatusMessage)):
            continue
        character = message.character_name if message.character_name is not None else message.role.value.upper()
        text = _content_to_text(message)
        if isinstance(message, ToolResultMessage):
            lines.append(f"## {character} ({message.tool_call_id})")
            lines.append(text[:TOOL_RESULT_PREVIEW_CHARS] + "..." if len(text) > TOOL_RESULT_PREVIEW_CHARS else text)
            lines.append("")
            continue

        calls = message.get_tool_calls() if isinstance(message, AssistantReplyMessage) else []
        if text:
            lines.extend((f"## {character}", text))
        for call in calls:
            args_excerpt = tool_call_arguments_text(call)[:200]
            lines.append(f"[tool_call: {call.name}({args_excerpt})]")
        if text or calls:
            lines.append("")
    return "\n".join(lines)


def history_to_summary_text(history: History) -> str:
    """Render History with the existing summary input limit."""
    result = messages_to_text(list(history.iter_messages()))
    if len(result) > SUMMARY_INPUT_MAX_CHARS:
        result = result[:SUMMARY_INPUT_MAX_CHARS] + "\n\n... [truncated]"
    return result


def extract_last_rounds(
    history: History,
    rounds: int = INHERIT_LAST_ROUNDS,
    include_tool_messages: bool = False,
) -> list[UserMessage | AssistantReplyMessage | ToolResultMessage]:
    """Return original message references starting at the Nth most recent top-level user message."""
    index = history.find_last_user_message_index(count=rounds)
    return [
        message for message in list(history.iter_messages())[index or 0:]
        if isinstance(message, (UserMessage, AssistantReplyMessage))
        or (include_tool_messages and isinstance(message, ToolResultMessage))
    ]


async def summarize_history(
    history: History,
    llm: BaseLLMClient,
    character: str = META_EXTRACTOR_CHARACTER,
) -> str:
    """Generate a session summary with the dedicated templates and character."""
    text = history_to_summary_text(history)
    system_prompt = read_template("compress.txt")
    user_prompt = read_template("compress_input.txt").replace("{{old_text}}", text)

    resp = await llm.chat(History(messages=[
        SystemPromptMessage(content=text_content_blocks(system_prompt)),
        UserMessage(content=text_content_blocks(user_prompt)),
    ]), character=character)
    result = (resp.content or "").strip()
    prefix = "Summary:"
    if result.lower().startswith(prefix.lower()):
        result = result[len(prefix):].strip()
    return result
