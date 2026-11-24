"""Chat Completions structured reasoning extension, at the SDK boundary."""

from typing import Any

from entity.puretype import AnswerPart, AssistantContent, CallPosition, ReasoningPart, TextFragment, ToolCallRequest


def merge_detail_deltas(parts: dict[tuple[str, Any], dict], details: list[dict]) -> None:
    for detail in details:
        key = ("index", detail["index"]) if "index" in detail else (
            ("id", detail["id"]) if detail.get("id") else ("arrival", len(parts))
        )
        target = parts.setdefault(key, {})
        for field, value in detail.items():
            if field in ("data", "signature", "text", "summary") and isinstance(value, str):
                target[field] = (target.get(field) or "") + value
            elif value is not None:
                target[field] = value


def chat_content(
    source: str, text: str, plain_reasoning: str | None, details: list[dict], calls: list[ToolCallRequest],
) -> AssistantContent | None:
    if not details:
        return None
    parts = []
    if all(type(detail.get("index")) is int for detail in details):
        details = sorted(details, key=lambda detail: detail["index"])
    for detail in details:
        data = dict(detail)
        kind = data.pop("type")
        part = ReasoningPart(reference=data.pop("id", None), signature=data.pop("signature", None))
        if kind == "reasoning.encrypted":
            part.encrypted = data.pop("data")
        elif kind == "reasoning.text":
            part.text = [TextFragment(text=data.pop("text"))]
        elif kind == "reasoning.summary":
            part.summary = [TextFragment(text=data.pop("summary"))]
        else:
            raise ValueError(f"Unsupported Chat Completions reasoning detail {kind!r}")
        part.attributes = data
        parts.append(part)
    if plain_reasoning and not any(part.summary or part.text for part in parts):
        parts[0].text = [TextFragment(text=plain_reasoning)]
    if text:
        parts.append(AnswerPart(fragments=[TextFragment(text=text)]))
    parts.extend(CallPosition(call_id=call.id) for call in calls)
    return AssistantContent(source=source, parts=parts)


def encode_reasoning_details(content: AssistantContent) -> list[dict]:
    result = []
    for part in content.parts:
        if not isinstance(part, ReasoningPart):
            continue
        data = dict(part.attributes)
        if part.reference is not None:
            data["id"] = part.reference
        if part.signature is not None:
            data["signature"] = part.signature
        if part.encrypted is not None:
            data.update(type="reasoning.encrypted", data=part.encrypted)
        elif part.summary:
            data.update(type="reasoning.summary", summary="".join(p.text for p in part.summary))
        else:
            data.update(type="reasoning.text", text="".join(p.text for p in part.text))
        result.append(data)
    return result
