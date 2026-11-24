"""Preserve signed thinking blocks in their original tool-use sequence."""

from typing import Any

from entity.puretype import AnswerPart, AssistantContent, CallPosition, ReasoningPart, TextFragment


def decode_block(block: dict[str, Any]) -> AnswerPart | ReasoningPart | CallPosition:
    kind = block["type"]
    if kind == "text":
        return AnswerPart(fragments=[TextFragment(text=block["text"], annotations=block.get("citations") or [])])
    if kind == "thinking":
        return ReasoningPart(text=[TextFragment(text=block["thinking"])], signature=block.get("signature"))
    if kind == "redacted_thinking":
        return ReasoningPart(encrypted=block["data"])
    if kind == "tool_use":
        return CallPosition(call_id=block["id"], attributes={key: value for key, value in block.items()
                            if key not in ("id", "name", "type", "input")})
    raise ValueError(f"Unsupported Anthropic output block {kind!r}")


def encode_blocks(content: AssistantContent, calls: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    blocks = []
    for part in content.parts:
        if isinstance(part, ReasoningPart):
            if part.encrypted is not None:
                blocks.append({"type": "redacted_thinking", "data": part.encrypted})
            elif part.signature:
                blocks.append({"type": "thinking", "thinking": "".join(p.text for p in part.text), "signature": part.signature})
            else:
                raise ValueError("Cannot replay an unsigned Anthropic thinking block")
        elif isinstance(part, AnswerPart):
            for fragment in part.fragments:
                block = {"type": "text", "text": fragment.text}
                if fragment.annotations:
                    block["citations"] = fragment.annotations
                blocks.append(block)
        elif isinstance(part, CallPosition):
            blocks.append({**part.attributes, **calls.pop(part.call_id)})
        else:
            raise ValueError("Unsupported native Anthropic content")
    if calls:
        raise ValueError("Missing Anthropic tool use position")
    return blocks
