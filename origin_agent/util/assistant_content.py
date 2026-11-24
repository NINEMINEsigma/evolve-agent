"""Protocol-independent projections of ordered assistant content."""

from urllib.parse import quote
import hashlib
import json

from entity.puretype import (
    AnswerPart, AssistantContent, PresentedAssistantContent, ReasoningPart,
    ReplyDisplayPart, ReplyTextPart,
)


def source_identity(protocol: str, endpoint: str, model: str, profile: str = "") -> str:
    namespace = json.dumps([profile, endpoint, model])
    return protocol + "/" + hashlib.sha256(namespace.encode()).hexdigest()


def _answer_part_text(part: AnswerPart) -> str:
    pieces: list[str] = []
    files: dict[str, None] = {}
    number = 0
    for fragment in part.fragments:
        links: list[tuple[int, str]] = []
        for citation in fragment.annotations:
            url, end = citation.get("url"), citation.get("end_index")
            if isinstance(url, str) and type(end) is int:
                number += 1
                target = quote(url, safe=":/?#[]@!$&'()*+,;=%")
                links.append((end, f" [{number}](<{target}>)"))
            filename = citation.get("filename")
            if isinstance(filename, str):
                files[filename] = None
        start = 0
        for end, link in sorted(links, key=lambda entry: entry[0]):
            pieces.extend((fragment.text[start:end], link))
            start = end
        pieces.append(fragment.text[start:])
    if files:
        pieces.append("\n\n" + "\n\n".join(files))
    return part.separator + "".join(pieces)


def answer_text(content: AssistantContent) -> str:
    return "".join(_answer_part_text(part) for part in content.parts if isinstance(part, AnswerPart))


def reasoning_text(content: AssistantContent) -> str | None:
    return "".join(fragment.text for part in content.parts if isinstance(part, ReasoningPart)
                   for fragment in (part.summary or part.text)) or None


def reply_display_parts(content: object) -> list[ReplyDisplayPart] | None:
    if not isinstance(content, AssistantContent) or isinstance(content, PresentedAssistantContent):
        return None
    parts: list[ReplyDisplayPart] = []
    for index, part in enumerate(content.parts):
        if isinstance(part, AnswerPart):
            text = _answer_part_text(part)
            if text:
                parts.append(ReplyTextPart(index=index, kind="answer", text=text))
        elif isinstance(part, ReasoningPart):
            text = "".join(fragment.text for fragment in (part.summary or part.text))
            if text:
                parts.append(ReplyTextPart(index=index, kind="reasoning", text=text))
    return parts
