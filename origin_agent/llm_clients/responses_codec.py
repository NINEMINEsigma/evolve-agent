"""Translate Responses output items to and from formal assistant content."""

from typing import Any

from entity.puretype import AnswerPart, AssistantContent, CallPosition, ReasoningPart, TextFragment


def decode_items(source: str, items: list[dict[str, Any]]) -> AssistantContent:
    parts = []
    separator = ""
    for raw in items:
        fields = dict(raw)
        kind = fields.pop("type")
        reference = fields.pop("id", None)
        if kind == "function_call":
            fields.pop("arguments", None)
            fields.pop("name", None)
            parts.append(CallPosition(call_id=fields.pop("call_id"), reference=reference, attributes=fields))
        elif kind == "message":
            fragments = []
            for raw_fragment in fields.pop("content"):
                fragment = dict(raw_fragment)
                variant = fragment.pop("type")
                if variant not in ("refusal", "output_text"):
                    raise ValueError(f"Unsupported assistant text part {variant!r}")
                refused = variant == "refusal"
                fragments.append(TextFragment(text=fragment.pop("refusal" if refused else "text"),
                    refused=refused, annotations=fragment.pop("annotations", []), attributes=fragment))
            if fields.pop("role", "assistant") != "assistant" or fields.pop("status") != "completed":
                raise ValueError("Expected a completed assistant message")
            parts.append(AnswerPart(reference=reference, phase=fields.pop("phase", None), separator=separator,
                                    fragments=fragments, attributes=fields))
            separator = "\n\n"
        elif kind == "reasoning":
            def fragments(key: str) -> list[TextFragment]:
                return [TextFragment(text=part["text"], attributes={k: v for k, v in part.items() if k not in ("type", "text")})
                        for part in fields.pop(key, []) or ()]
            parts.append(ReasoningPart(reference=reference, text=fragments("content"), summary=fragments("summary"),
                encrypted=fields.pop("encrypted_content", None), signature=fields.pop("signature", None), attributes=fields))
        else:
            raise ValueError(f"Unsupported Responses output item {kind!r}")
    return AssistantContent(source=source, parts=parts)


def encode_items(content: AssistantContent, calls: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    output = []
    for part in content.parts:
        if isinstance(part, CallPosition):
            item = {**part.attributes, **calls.pop(part.call_id)}
        elif isinstance(part, AnswerPart):
            fragments = [
                {**fragment.attributes, "type": "refusal", "refusal": fragment.text} if fragment.refused else
                {**fragment.attributes, "type": "output_text", "text": fragment.text, "annotations": fragment.annotations}
                for fragment in part.fragments
            ]
            item = {**part.attributes, "type": "message", "role": "assistant", "status": "completed", "content": fragments}
            if part.phase is not None:
                item["phase"] = part.phase
        elif isinstance(part, ReasoningPart):
            item = {**part.attributes, "type": "reasoning",
                    "summary": [{**f.attributes, "type": "summary_text", "text": f.text} for f in part.summary]}
            if part.text:
                item["content"] = [{**f.attributes, "type": "reasoning_text", "text": f.text} for f in part.text]
            if part.encrypted is not None:
                item["encrypted_content"] = part.encrypted
            if part.signature is not None:
                item["signature"] = part.signature
        else:
            raise TypeError("Unknown assistant content part")
        if part.reference is not None:
            item["id"] = part.reference
        output.append(item)
    if calls:
        raise ValueError("Assistant content is missing a local call position")
    return output
