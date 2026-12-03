"""Convert current model messages to Chat Completions and Anthropic request formats."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from typing import Any

from entity.error import UnsupportedModalityError
from entity.history_type import (
    AssistantReplyMessage, FormalBlock, HistoryMessage, ImageBlock, ModelMessage,
    StructuredDataBlock, SystemPromptMessage, TextBlock, ToolResultMessage, UserMessage,
)
from llm_clients.anthropic_codec import encode_blocks
from llm_clients.chat_reasoning import encode_reasoning_details
from llm_clients.message_view import render_message, request_template_reader
from util.assistant_content import reply_reasoning_text
from util.message_content import block_as_object, message_to_plain_text


def to_openai_message(
    message: ModelMessage,
    current_character_agent: str,
    is_last_user_message: bool = False,
    *,
    template_reader: Callable[[str], str] | None = None,
    **kwargs: Any,
) -> dict[str, Any] | None:
    content = render_message(
        message, current_character_agent, is_last_user_message=is_last_user_message,
        template_reader=template_reader, **kwargs,
    )
    if content is None:
        return None
    raw: dict[str, Any] = {
        "role": message.role.value,
        "content": [block_as_object(block) for block in content] if isinstance(content, list) else content,
    }
    if isinstance(message, ToolResultMessage):
        raw["tool_call_id"] = message.tool_call_id
    elif isinstance(message, AssistantReplyMessage):
        if message.character_name != current_character_agent:
            raw["role"] = "user"
            return raw
        reasoning = reply_reasoning_text(message.parts)
        if reasoning:
            raw["reasoning_content"] = reasoning
        calls = message.get_tool_calls()
        if calls:
            raw["tool_calls"] = [
                {"type": "function", "id": call.id, "function": {
                    "name": call.name,
                    "arguments": call.arguments if isinstance(call.arguments, str) else json.dumps(
                        call.arguments, ensure_ascii=False, allow_nan=False,
                    ),
                }} for call in calls
            ]
    return raw


def messages_to_openai_list(
    messages: Sequence[ModelMessage],
    current_character_agent: str,
    *,
    last_user_message: UserMessage | None = None,
    source: str = "",
    template_reader: Callable[[str], str] | None = None,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    reader = request_template_reader(template_reader)
    for message in messages:
        raw = to_openai_message(
            message, current_character_agent, is_last_user_message=message is last_user_message,
            template_reader=reader, **kwargs,
        )
        if raw is None:
            continue
        if (isinstance(message, AssistantReplyMessage) and raw["role"] == "assistant"
                and source and message.source == source):
            details = encode_reasoning_details(message.parts)
            if details:
                raw["reasoning_details"] = details
                if any(detail["type"] != "reasoning.encrypted" for detail in details):
                    raw.pop("reasoning_content", None)
        result.append(raw)
    return result


def to_summary_dict(message: HistoryMessage) -> dict[str, Any]:
    return {"role": message.role.value, "content": message_to_plain_text(message)}


def _image_url_to_anthropic_image(url: str) -> dict[str, Any] | None:
    if not url:
        return None
    if url.startswith("data:"):
        match = re.fullmatch(r"data:([^;]+);base64,(.+)", url)
        if not match:
            return None
        return {"type": "image", "source": {"type": "base64", "media_type": match[1], "data": match[2]}}
    return {"type": "image", "source": {"type": "url", "url": url}}


def _content_to_anthropic_blocks(content: str | list[FormalBlock]) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}] if content else []
    result: list[dict[str, Any]] = []
    for block in content:
        if isinstance(block, (TextBlock, StructuredDataBlock)):
            result.append(block_as_object(block))
        elif isinstance(block, ImageBlock):
            image = _image_url_to_anthropic_image(block.image_url)
            if image is None:
                raise UnsupportedModalityError("Invalid Anthropic image source")
            result.append(image)
        else:
            raise UnsupportedModalityError(f"Anthropic input cannot represent {type(block).__name__}")
    return result


def messages_to_anthropic_list(
    messages: Sequence[ModelMessage],
    current_character_agent: str,
    *,
    last_user_message: UserMessage | None = None,
    source: str = "",
    template_reader: Callable[[str], str] | None = None,
    **kwargs: Any,
) -> tuple[list[dict[str, Any]], str]:
    system_parts: list[str] = []
    result: list[dict[str, Any]] = []
    pending_tool_results: list[dict[str, Any]] = []
    reader = request_template_reader(template_reader)

    def flush_tool_results() -> None:
        if pending_tool_results:
            result.append({"role": "user", "content": list(pending_tool_results)})
            pending_tool_results.clear()

    for message in messages:
        if not message.is_visible_to(current_character_agent):
            continue
        own_reply = isinstance(message, AssistantReplyMessage) and message.character_name == current_character_agent
        if own_reply and source and message.source == source:
            flush_tool_results()
            native = encode_blocks(message.parts)
            if native:
                result.append({"role": "assistant", "content": native})
            continue
        content = render_message(
            message, current_character_agent, is_last_user_message=message is last_user_message,
            template_reader=reader, **kwargs,
        )
        if content is None:
            continue
        if isinstance(message, SystemPromptMessage):
            if isinstance(content, str):
                if content.strip():
                    system_parts.append(content)
            else:
                for block in content:
                    if not isinstance(block, (TextBlock, StructuredDataBlock)):
                        raise UnsupportedModalityError("Anthropic system instructions require text")
                    system_parts.append(block_as_object(block)["text"])
        elif isinstance(message, ToolResultMessage):
            pending_tool_results.append({
                "type": "tool_result", "tool_use_id": message.tool_call_id,
                "content": _content_to_anthropic_blocks(content) or [{"type": "text", "text": ""}],
                "is_error": message.is_error,
            })
        else:
            flush_tool_results()
            blocks = _content_to_anthropic_blocks(content)
            if own_reply:
                blocks.extend(encode_blocks(message.get_tool_calls()))
            if blocks:
                result.append({"role": "assistant" if own_reply else "user", "content": blocks})
    flush_tool_results()
    return result, "\n\n".join(system_parts)
