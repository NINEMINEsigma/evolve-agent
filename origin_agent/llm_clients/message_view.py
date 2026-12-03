"""Render current model messages with their role and context extensions."""

import json
from collections.abc import Callable
from functools import cache
from typing import Any

from entity.constant import MOD_FIXATOR_END, MOD_FIXATOR_START, USER_CHARACTER_NAME
from entity.history_type import (
    CharacterConversationMessage, ContextExtensionBlock, ExtensionMode, FormalBlock, ModelMessage, TextBlock,
    ToolResultMessage, UserMessage,
)
from util.message_content import message_body, single_text_block_text
from util.templates import read_template
from util.tool_results import tool_result_blocks


def request_template_reader(reader: Callable[[str], str] | None) -> Callable[[str], str]:
    return cache(reader or read_template)


def _extension_text(block: ContextExtensionBlock) -> str:
    if block.mode is ExtensionMode.Mod:
        return f"{MOD_FIXATOR_START}\nMod: {block.tag}\n\n{block.text}{MOD_FIXATOR_END}"
    tag = f"{block.tag}_fixator" if block.mode is ExtensionMode.Fixator else block.tag
    return f"<|im_{tag}_start|>{block.text}<|im_{tag}_end|>"


def message_suffixes(message: UserMessage) -> tuple[str, str]:
    fixed = [_extension_text(block) for mode in (ExtensionMode.Fixator, ExtensionMode.Mod)
             for block in message.context_extensions if block.mode is mode]
    dynamic = [_extension_text(block) for block in message.context_extensions if block.mode is ExtensionMode.Lastest]
    return "\n".join(fixed), "\n".join(dynamic)


def render_message(
    message: ModelMessage, character: str, *, is_last_user_message: bool = False,
    template_reader: Callable[[str], str] | None = None, **values: Any,
) -> str | list[FormalBlock] | None:
    if not message.is_visible_to(character):
        return None

    def substitute(text: str) -> str:
        for key, value in values.items():
            text = text.replace("{{" + key + "}}", str(value))
        return text

    if isinstance(message, ToolResultMessage):
        return tool_result_blocks(message)
    body = message_body(message)
    result: str | list[FormalBlock]
    if isinstance(body, str):
        result = substitute(body)
    elif isinstance(body, dict):
        result = json.dumps({**body, **values}, ensure_ascii=False, allow_nan=False)
    elif not body:
        result = ""
    elif (text := single_text_block_text(body)) is not None:
        result = substitute(text)
    else:
        result = [block.model_copy(update={"text": substitute(block.text)})
                  if isinstance(block, TextBlock) else block for block in body]

    if not isinstance(message, CharacterConversationMessage) or message.character_name is None:
        return result
    if message.character_name == character:
        if not isinstance(message, UserMessage):
            return result
        mods = "\n".join(_extension_text(block) for block in message.context_extensions if block.mode is ExtensionMode.Mod)
        if not mods:
            return result
        return [*result, TextBlock(text=mods)] if isinstance(result, list) else f"{result}\n{mods}"

    reader = template_reader or read_template
    audience = f"{', '.join(message.visible_characters)} and the {USER_CHARACTER_NAME}" if message.visible_characters else f"Just {USER_CHARACTER_NAME}"
    prefix = reader("messages/role_prefix.txt").replace("{{MESSAGE_SENDER}}", message.character_name)
    prefix = prefix.replace("{{VISIBLE_CHARACTERS}}", audience).replace(
        "{{RESPONSE_CHARACTERS}}", ", ".join(message.response_characters or ()) or "the current agent",
    )
    suffix = ""
    if isinstance(message, UserMessage):
        suffix, dynamic = message_suffixes(message)
        if is_last_user_message:
            prefix = reader("messages/identity_prefix.txt").replace("{{CURRENT_CHARACTER}}", character) + prefix
            suffix += dynamic
    if isinstance(result, list):
        return [TextBlock(text=prefix + "\n---\n"), *result, TextBlock(text="\n---\n" + suffix)]
    return f"{prefix}\n---\n{result}\n---\n{suffix}"
