"""Render visible formal content, role identity and suffixes for a model request."""

import json
from collections.abc import Callable
from functools import cache
from typing import Any

from entity.constant import USER_CHARACTER_NAME
from entity.messages import BaseMessage, CharacterConversationMessage, MessageBlock, ModTextBlock, TextBlock, ToolResultMessage
from util.message_content import single_text_block_text
from util.templates import read_template


def request_template_reader(reader: Callable[[str], str] | None) -> Callable[[str], str]:
    return cache(reader or read_template)


def render_message(message: BaseMessage, character: str, *, is_last_user_message: bool = False,
                   template_reader: Callable[[str], str] | None = None, **values: Any) -> str | list[MessageBlock] | None:
    if not message.is_visible_to(character):
        return None

    def substitute(text: str) -> str:
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", str(value))
        return text

    if isinstance(message, ToolResultMessage):
        return message.get_content()
    content = message.get_content()
    result: str | list[MessageBlock]
    if isinstance(content, str):
        result = substitute(content)
    elif isinstance(content, dict):
        result = json.dumps({**content, **values}, ensure_ascii=False)
    elif not content:
        result = ""
    elif (text := single_text_block_text(content)) is not None:
        result = substitute(text)
    else:
        result = [
            TextBlock(text=substitute(block.to_text()))
            if isinstance(block, TextBlock) and not isinstance(block, ModTextBlock) else block
            for block in content
        ]
    if not isinstance(message, CharacterConversationMessage) or message.character_name == character:
        suffix = BaseMessage.get_message_suffix(message, character)
        if suffix:
            return [*result, TextBlock(text=suffix)] if isinstance(result, list) else f"{result}\n{suffix}"
        return result

    reader = template_reader or read_template
    audience = f"{', '.join(message.visible_characters)} and the {USER_CHARACTER_NAME}" if message.visible_characters else f"Just {USER_CHARACTER_NAME}"
    prefix = reader("messages/role_prefix.txt").replace("{{MESSAGE_SENDER}}", message.character_name)
    prefix = prefix.replace("{{VISIBLE_CHARACTERS}}", audience).replace("{{RESPONSE_CHARACTERS}}", ", ".join(message.response_characters or ()) or "the current agent")
    if is_last_user_message:
        prefix = reader("messages/identity_prefix.txt").replace("{{CURRENT_CHARACTER}}", character) + prefix
    suffix = message.get_message_suffix(character) or ""
    if is_last_user_message:
        suffix += message.get_dynamic_message_suffix() or ""
    if isinstance(result, list):
        return [TextBlock(text=prefix + "\n---\n"), *result, TextBlock(text="\n---\n" + suffix)]
    return f"{prefix}\n---\n{result}\n---\n{suffix}"
