"""Translate Anthropic blocks while preserving native reply order and signed thinking."""

from collections.abc import Sequence
from typing import Any

from entity.error import UnsupportedModalityError
from entity.history_type import ReasoningPart, ReplyBodyPart, ReplyPart, ReplyToolCallPart, TextBlock


def decode_block(block: dict[str, Any]) -> ReplyPart:
    kind = block["type"]
    if kind == "text":
        return ReplyBodyPart(blocks=[TextBlock(text=block["text"])])
    if kind == "thinking":
        return ReasoningPart(text=[TextBlock(text=block["thinking"])], signature=block.get("signature"))
    if kind == "redacted_thinking":
        return ReasoningPart(encrypted=block["data"])
    if kind == "tool_use":
        arguments = block["input"]
        if not isinstance(arguments, dict):
            raise ValueError("Anthropic tool input must be a JSON object")
        return ReplyToolCallPart(id=block["id"], name=block["name"], arguments=arguments)
    raise ValueError(f"Unsupported Anthropic output block {kind!r}")


def encode_blocks(parts: Sequence[ReplyPart]) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for part in parts:
        if isinstance(part, ReasoningPart):
            if part.encrypted is not None:
                blocks.append({"type": "redacted_thinking", "data": part.encrypted})
            elif part.signature:
                blocks.append({"type": "thinking", "thinking": "".join(block.text for block in part.text),
                               "signature": part.signature})
            else:
                raise ValueError("Cannot replay an unsigned Anthropic thinking block")
        elif isinstance(part, ReplyBodyPart):
            for block in part.blocks:
                if not isinstance(block, TextBlock):
                    raise UnsupportedModalityError("Anthropic assistant replay requires text blocks")
                blocks.append({"type": "text", "text": block.text})
        else:
            if isinstance(part.arguments, str):
                raise ValueError(f"Anthropic requires object arguments for tool call {part.id!r}")
            blocks.append({"type": "tool_use", "id": part.id, "name": part.name, "input": part.arguments})
    return blocks
