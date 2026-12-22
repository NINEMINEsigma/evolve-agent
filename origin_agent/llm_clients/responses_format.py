"""Project the prepared model view into Responses input items."""

import json
from collections.abc import Callable
from typing import Any

from abstract.llm.history_context import MediaWireObserver
from entity.error import UnsupportedModalityError
from entity.history_type import AssistantReplyMessage, FormalBlock, ImageBlock, StructuredDataBlock, TextBlock, ToolResultMessage
from entity.puretype_after import PreparedMultimodalRequest
from llm_clients.message_view import render_message, request_template_reader
from llm_clients.responses_codec import encode_call, encode_items


def _input_content(
    content: str | list[FormalBlock], *, observe_media: MediaWireObserver | None = None,
) -> str | list[dict[str, Any]]:
    if isinstance(content, str):
        return content
    result: list[dict[str, Any]] = []
    for block in content:
        if isinstance(block, TextBlock):
            result.append({"type": "input_text", "text": block.text})
        elif isinstance(block, StructuredDataBlock):
            result.append({"type": "input_text", "text": json.dumps(block.data, ensure_ascii=False, allow_nan=False)})
        elif isinstance(block, ImageBlock):
            node = {"type": "input_image", "image_url": block.image_url, "detail": "auto"}
            if observe_media is not None:
                observe_media(block, node)
            result.append(node)
        else:
            raise UnsupportedModalityError(f"Responses input cannot represent {type(block).__name__}")
    return result


def responses_input(
    view: PreparedMultimodalRequest, character: str, scope: str, template_reader: Callable[[str], str],
    *, observe_media: MediaWireObserver | None = None,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    reader = request_template_reader(template_reader)
    for message in view.messages:
        if not message.is_visible_to(character):
            continue
        calls: list[dict[str, Any]] = []
        role = message.role.value
        if isinstance(message, AssistantReplyMessage):
            if message.character_name == character:
                if message.source == scope:
                    result.extend(encode_items(message.parts))
                    continue
                calls = [encode_call(call) for call in message.get_tool_calls()]
            else:
                role = "user"
        body = render_message(
            message, character, is_last_user_message=message is view.last_user_message, template_reader=reader,
        )
        if body is None:
            continue
        content = _input_content(body, observe_media=observe_media)
        if isinstance(message, ToolResultMessage):
            result.append({"type": "function_call_output", "call_id": message.tool_call_id, "output": content})
        else:
            if content or not calls:
                result.append({"role": role, "content": content})
            result.extend(calls)
    return result
