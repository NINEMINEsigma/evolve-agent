"""Project visible History into the Responses input item sequence."""

from collections.abc import Callable
from typing import Any

from llm_clients.responses_codec import encode_items
from llm_clients.message_view import render_message, request_template_reader
from entity.puretype import AssistantContent
from entity.error import UnsupportedModalityError
from entity.messages import BaseMessage, CharacterConversationMessage, ImageBlock, MessageBlock, StructuredDataBlock, TextBlock, ToolResultMessage


def _input_content(content: str | list[MessageBlock]) -> str | list[dict[str, Any]]:
    if isinstance(content, str):
        return content
    blocks = []
    for block in content:
        if isinstance(block, (TextBlock, StructuredDataBlock)):
            blocks.append({"type": "input_text", "text": block.to_text()})
        elif isinstance(block, ImageBlock):
            blocks.append({"type": "input_image", "image_url": block.image_url, "detail": "auto"})
        else:
            raise UnsupportedModalityError(f"Responses input cannot represent {type(block).__name__}")
    return blocks


def responses_input(
    messages: list[BaseMessage], character: str, last_user_message: CharacterConversationMessage | None,
    scope: str, template_reader: Callable[[str], str],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    template_reader = request_template_reader(template_reader)
    for message in messages:
        if not message.is_visible_to(character):
            continue
        calls = {}
        role = message.role.value
        if isinstance(message, CharacterConversationMessage) and message.character_name == character:
            calls = {call.id: {"type": "function_call", "call_id": call.id, "name": call.name, "arguments": call.arguments_text()}
                     for call in message.tool_calls or ()}
            if isinstance(message.content, AssistantContent) and message.content.source == scope:
                items.extend(encode_items(message.content, calls))
                continue
        elif isinstance(message, CharacterConversationMessage):
            role = "user"
        rendered = render_message(
            message, character, is_last_user_message=message is last_user_message,
            template_reader=template_reader,
        )
        if rendered is None:
            continue
        content = _input_content(rendered)
        if isinstance(message, ToolResultMessage):
            items.append({"type": "function_call_output", "call_id": message.tool_call_id, "output": content})
        else:
            if content or not calls:
                items.append({"role": role, "content": content})
            items.extend(calls.values())
    return items
