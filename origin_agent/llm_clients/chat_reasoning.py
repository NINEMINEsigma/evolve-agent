"""Chat Completions structured reasoning extension, at the SDK boundary."""

from collections.abc import Sequence
from typing import Any

from entity.history_type import ReasoningPart, ReplyBodyPart, ReplyPart, ReplyToolCallPart, TextBlock
from entity.puretype import ToolCallRequest


def _detail_index(detail: dict[str, Any]) -> int | None:
    index = detail.get("index")
    if index is not None and type(index) is not int:
        raise ValueError("Chat Completions reasoning detail index must be an integer")
    return index


def merge_detail_deltas(
    parts: dict[tuple[str, int | str], dict[str, Any]], details: Sequence[dict[str, Any]],
) -> None:
    for detail in details:
        index = _detail_index(detail)
        reference = detail.get("id")
        if index is not None:
            key = ("index", index)
        elif reference:
            key = ("id", reference)
        else:
            key = ("arrival", len(parts))
        target = parts.setdefault(key, {})
        for field in ("data", "signature", "text", "summary"):
            fragment = detail.get(field)
            if fragment is not None:
                if not isinstance(fragment, str):
                    raise ValueError(f"Invalid Chat Completions reasoning {field} fragment")
                target[field] = target.get(field, "") + fragment
        for field in ("type", "id", "index"):
            value = detail.get(field)
            if value is not None and target.setdefault(field, value) != value:
                raise ValueError(f"Conflicting Chat Completions reasoning detail {field}")


def _decode_reasoning_detail(detail: dict[str, Any]) -> ReasoningPart:
    part = ReasoningPart(
        reference=detail.get("id"), signature=detail.get("signature"), index=_detail_index(detail),
    )
    kind = detail["type"]
    if kind == "reasoning.encrypted":
        part.encrypted = detail["data"]
    elif kind == "reasoning.text":
        part.text = [TextBlock(text=detail["text"])]
    elif kind == "reasoning.summary":
        part.summary = [TextBlock(text=detail["summary"])]
    else:
        raise ValueError(f"Unsupported Chat Completions reasoning detail {kind!r}")
    return part


def chat_reply_parts(
    text: str, refusal: str, plain_reasoning: str | None, details: Sequence[dict[str, Any]],
    calls: Sequence[ToolCallRequest],
) -> list[ReplyPart]:
    reasoning = [_decode_reasoning_detail(detail) for detail in details]
    if all(part.index is not None for part in reasoning):
        reasoning.sort(key=lambda part: part.index if part.index is not None else 0)
    if plain_reasoning and not any(part.summary or part.text for part in reasoning):
        blocks = [TextBlock(text=plain_reasoning)]
        if reasoning:
            reasoning[0].text = blocks
        else:
            reasoning.append(ReasoningPart(text=blocks))

    parts: list[ReplyPart] = list(reasoning)
    body = [TextBlock(text=text)] if text else []
    if refusal:
        body.append(TextBlock(text=refusal, refused=True))
    if body:
        parts.append(ReplyBodyPart(blocks=list(body)))
    parts.extend(ReplyToolCallPart(id=call.id, name=call.name, arguments=call.arguments) for call in calls)
    return parts


def encode_reasoning_details(parts: Sequence[ReplyPart]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for part in parts:
        if not isinstance(part, ReasoningPart):
            continue
        detail: dict[str, Any] = {}
        if part.index is not None:
            detail["index"] = part.index
        if part.reference is not None:
            detail["id"] = part.reference
        if part.signature is not None:
            detail["signature"] = part.signature
        if part.encrypted is not None:
            detail.update(type="reasoning.encrypted", data=part.encrypted)
        elif part.summary:
            detail.update(type="reasoning.summary", summary="".join(block.text for block in part.summary))
        else:
            detail.update(type="reasoning.text", text="".join(block.text for block in part.text))
        result.append(detail)
    return result
