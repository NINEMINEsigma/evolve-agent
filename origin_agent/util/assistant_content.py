"""Project the ordered parts of a current assistant reply."""

from collections.abc import Sequence
import hashlib
import json

from entity.history_type import ReasoningPart, ReplyBodyPart, ReplyPart, ReplyToolCallPart, TextBlock
from entity.puretype import ReplyDisplayPart, ReplyTextPart, ToolCallRequest


def source_identity(protocol: str, endpoint: str, model: str, profile: str = "") -> str:
    namespace = json.dumps([profile, endpoint, model])
    return protocol + "/" + hashlib.sha256(namespace.encode()).hexdigest()


def _body_text(part: ReplyBodyPart) -> str:
    text = "".join(block.text for block in part.blocks if isinstance(block, TextBlock))
    return part.separator + text if text else ""


def reply_body_text(parts: Sequence[ReplyPart]) -> str:
    return "".join(_body_text(part) for part in parts if isinstance(part, ReplyBodyPart))


def _reasoning_text(part: ReasoningPart) -> str:
    return "".join(block.text for block in (part.summary or part.text))


def reply_reasoning_text(parts: Sequence[ReplyPart]) -> str | None:
    return "".join(_reasoning_text(part) for part in parts if isinstance(part, ReasoningPart)) or None


def build_reply_parts(
    content: str, reasoning: str | None, calls: Sequence[ToolCallRequest] = (),
) -> list[ReplyPart]:
    parts: list[ReplyPart] = []
    if reasoning:
        parts.append(ReasoningPart(text=[TextBlock(text=reasoning)]))
    if content:
        parts.append(ReplyBodyPart(blocks=[TextBlock(text=content)]))
    parts.extend(ReplyToolCallPart(id=call.id, name=call.name, arguments=call.arguments) for call in calls)
    return parts


def reply_display_parts(parts: Sequence[ReplyPart] | None) -> list[ReplyDisplayPart] | None:
    if parts is None or any(
        isinstance(part, ReplyBodyPart) and any(not isinstance(block, TextBlock) for block in part.blocks)
        for part in parts
    ):
        return None
    result: list[ReplyDisplayPart] = []
    for index, part in enumerate(parts):
        if isinstance(part, ReplyBodyPart):
            text = _body_text(part)
            if text:
                result.append(ReplyTextPart(index=index, kind="answer", text=text))
        elif isinstance(part, ReasoningPart):
            # A provider summary is the public reasoning view. Keep each summary
            # block separate so the frontend can render the chain in order.
            if part.summary:
                for part_index, block in enumerate(part.summary):
                    if block.text:
                        result.append(ReplyTextPart(
                            index=index, kind="summary", text=block.text, part_index=part_index,
                        ))
            else:
                text = "".join(block.text for block in part.text)
                if text:
                    result.append(ReplyTextPart(index=index, kind="reasoning", text=text))
    return result
