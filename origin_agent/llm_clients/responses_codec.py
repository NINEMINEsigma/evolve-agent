"""Translate Responses output items to and from current reply parts."""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from entity.error import UnsupportedModalityError
from entity.history_type import FormalBlock, ReasoningPart, ReplyBodyPart, ReplyPart, ReplyToolCallPart, TextBlock
from entity.puretype import ToolCallRequest


def decode_items(items: Sequence[dict[str, Any]], calls: Mapping[str, ToolCallRequest]) -> list[ReplyPart]:
    parts: list[ReplyPart] = []
    separator = ""
    for raw in items:
        kind = raw["type"]
        reference = raw.get("id")
        if kind == "function_call":
            call = calls[raw["call_id"]]
            parts.append(ReplyToolCallPart(id=call.id, name=call.name, arguments=call.arguments, reference=reference))
        elif kind == "message":
            if raw.get("role", "assistant") != "assistant" or raw["status"] != "completed":
                raise ValueError("Expected a completed assistant message")
            blocks: list[FormalBlock] = []
            for fragment in raw["content"]:
                variant = fragment["type"]
                if variant == "output_text":
                    blocks.append(TextBlock(text=fragment["text"]))
                elif variant == "refusal":
                    blocks.append(TextBlock(text=fragment["refusal"], refused=True))
                else:
                    raise ValueError(f"Unsupported assistant text part {variant!r}")
            parts.append(ReplyBodyPart(blocks=blocks, reference=reference, phase=raw.get("phase"), separator=separator))
            separator = "\n\n"
        elif kind == "reasoning":
            parts.append(ReasoningPart(
                reference=reference, encrypted=raw.get("encrypted_content"), signature=raw.get("signature"),
                text=[TextBlock(text=part["text"]) for part in raw.get("content") or ()],
                summary=[TextBlock(text=part["text"]) for part in raw.get("summary") or ()],
            ))
        else:
            raise ValueError(f"Unsupported Responses output item {kind!r}")
    return parts


def encode_call(call: ReplyToolCallPart) -> dict[str, Any]:
    arguments = call.arguments if isinstance(call.arguments, str) else json.dumps(
        call.arguments, ensure_ascii=False, allow_nan=False,
    )
    return {"type": "function_call", "call_id": call.id, "name": call.name, "arguments": arguments}


def encode_items(parts: Sequence[ReplyPart]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for part in parts:
        if isinstance(part, ReplyToolCallPart):
            item = encode_call(part)
        elif isinstance(part, ReplyBodyPart):
            fragments: list[dict[str, Any]] = []
            for block in part.blocks:
                if not isinstance(block, TextBlock):
                    raise UnsupportedModalityError("Responses assistant replay requires output text blocks")
                fragments.append({"type": "refusal", "refusal": block.text} if block.refused else
                                 {"type": "output_text", "text": block.text, "annotations": []})
            item = {"type": "message", "role": "assistant", "status": "completed", "content": fragments}
            if part.phase is not None:
                item["phase"] = part.phase
        else:
            item = {"type": "reasoning", "summary": [
                {"type": "summary_text", "text": block.text} for block in part.summary
            ]}
            if part.text:
                item["content"] = [{"type": "reasoning_text", "text": block.text} for block in part.text]
            if part.encrypted is not None:
                item["encrypted_content"] = part.encrypted
            if part.signature is not None:
                item["signature"] = part.signature
        if part.reference is not None:
            item["id"] = part.reference
        output.append(item)
    return output
