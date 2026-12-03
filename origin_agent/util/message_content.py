"""Convert wire blocks and traverse or copy current History content."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence

from entity.constant import AUDIO_FORMAT_MIME_SUBTYPE, TOOL_MEDIA_REFERENCE_TEMPLATE
from entity.history_type import (
    AssistantReplyMessage, AudioBlock, FormalBlock, HistoryMessage, ImageBlock, ReplyBodyPart, StructuredDataBlock,
    TextBlock, ToolResultMessage, VideoBlock,
)
from entity.puretype import JSONObject, MessageContent
from entity.puretype_after import MessageBlockLocation
from util.tool_results import embedded_blocks, tool_result_blocks


def text_content_blocks(text: str) -> list[FormalBlock]:
    return [TextBlock(text=text)] if text else []


def single_text_block_text(blocks: Sequence[FormalBlock]) -> str | None:
    if len(blocks) == 1 and isinstance(blocks[0], TextBlock):
        return blocks[0].text
    return None


def _required_text(data: dict, key: str, *, nonempty: bool = True) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise TypeError(f"Content field {key!r} must be a string")
    if nonempty and not value.strip():
        raise ValueError(f"Content field {key!r} must not be empty")
    return value


def _required_object(data: dict, key: str) -> dict:
    value = data.get(key)
    if not isinstance(value, dict):
        raise TypeError(f"Content field {key!r} must be an object")
    return value


def parse_content_blocks(content: MessageContent) -> list[FormalBlock]:
    if isinstance(content, str):
        return [TextBlock(text=content)]
    if not isinstance(content, list):
        raise TypeError("Wire content must be a string or a list")
    blocks: list[FormalBlock] = []
    for item in content:
        if not isinstance(item, dict):
            raise TypeError("Wire content blocks must be objects")
        kind = _required_text(item, "type")
        if kind == "text":
            blocks.append(TextBlock(text=_required_text(item, "text", nonempty=False)))
        elif kind == "image_url":
            image = _required_object(item, "image_url")
            blocks.append(ImageBlock(image_url=_required_text(image, "url")))
        elif kind == "input_audio":
            audio = _required_object(item, "input_audio")
            data = _required_text(audio, "data")
            audio_format = _required_text(audio, "format")
            if data.startswith("data:"):
                header, separator, payload = data.partition(",")
                if not separator or not header.startswith("data:audio/") or not header.endswith(";base64"):
                    raise ValueError("Audio data URL must contain Base64 audio")
                if not payload.strip():
                    raise ValueError("Audio data URL payload must not be empty")
                data = payload
            blocks.append(AudioBlock(data=data, format=audio_format))
        elif kind == "video_url":
            video = _required_object(item, "video_url")
            blocks.append(VideoBlock(video_url=_required_text(video, "url")))
        else:
            raise ValueError(f"Unsupported wire content type: {kind}")
    return blocks


def block_as_object(block: FormalBlock) -> dict:
    if isinstance(block, TextBlock):
        return {"type": "text", "text": block.text}
    if isinstance(block, StructuredDataBlock):
        return {"type": "text", "text": json.dumps(block.data, ensure_ascii=False, allow_nan=False)}
    if isinstance(block, ImageBlock):
        return {"type": "image_url", "image_url": {"url": block.image_url}}
    if isinstance(block, AudioBlock):
        subtype = AUDIO_FORMAT_MIME_SUBTYPE.get(block.format, block.format)
        return {"type": "input_audio", "input_audio": {
            "data": f"data:audio/{subtype};base64,{block.data}", "format": block.format,
        }}
    if isinstance(block, VideoBlock):
        return {"type": "video_url", "video_url": {"url": block.video_url}}
    raise TypeError("Unsupported formal block")


def iter_message_blocks(message: HistoryMessage) -> Iterator[tuple[MessageBlockLocation, FormalBlock]]:
    if isinstance(message, AssistantReplyMessage):
        for part_index, part in enumerate(message.parts):
            if isinstance(part, ReplyBodyPart):
                for index, block in enumerate(part.blocks):
                    yield MessageBlockLocation(block_index=index, reply_part_index=part_index), block
        if isinstance(message.presentation, list):
            for index, block in enumerate(message.presentation):
                yield MessageBlockLocation(block_index=index, presentation=True), block
        return
    for index, block in enumerate(message.content):
        yield MessageBlockLocation(block_index=index), block
    if isinstance(message, ToolResultMessage):
        for embedded_index, embedded in enumerate(message.embedded_messages):
            for index, block in enumerate(embedded.content):
                yield MessageBlockLocation(block_index=index, embedded_message_index=embedded_index), block


def _validate_index(index: int, size: int) -> None:
    if type(index) is not int:
        raise TypeError("Content positions must be integers")
    if not 0 <= index < size:
        raise IndexError("Content position is outside the message")


def _replace_block(blocks: list[FormalBlock], index: int, block: FormalBlock) -> list[FormalBlock]:
    _validate_index(index, len(blocks))
    result = list(blocks)
    result[index] = block
    return result


def replace_message_block(message: HistoryMessage, location: MessageBlockLocation, block: FormalBlock) -> HistoryMessage:
    embedded_index, part_index, index = location.embedded_message_index, location.reply_part_index, location.block_index
    if sum((embedded_index is not None, part_index is not None, location.presentation)) > 1:
        raise ValueError("Conflicting History block locations")
    if embedded_index is not None:
        if not isinstance(message, ToolResultMessage):
            raise TypeError("Only tool results may contain embedded user messages")
        _validate_index(embedded_index, len(message.embedded_messages))
        embedded = list(message.embedded_messages)
        item = embedded[embedded_index]
        embedded[embedded_index] = item.model_copy(update={"content": _replace_block(item.content, index, block)})
        return message.model_copy(update={"embedded_messages": embedded})
    if part_index is not None:
        if not isinstance(message, AssistantReplyMessage):
            raise TypeError("Only assistant replies contain reply parts")
        _validate_index(part_index, len(message.parts))
        parts = list(message.parts)
        part = parts[part_index]
        if not isinstance(part, ReplyBodyPart):
            raise TypeError("Block location does not refer to a reply body")
        parts[part_index] = part.model_copy(update={"blocks": _replace_block(part.blocks, index, block)})
        return message.model_copy(update={"parts": parts})
    if location.presentation:
        if not isinstance(message, AssistantReplyMessage) or not isinstance(message.presentation, list):
            raise TypeError("Block location requires an assistant presentation block list")
        return message.model_copy(update={"presentation": _replace_block(message.presentation, index, block)})
    if isinstance(message, AssistantReplyMessage):
        raise TypeError("An assistant reply block location requires a reply part or presentation")
    return message.model_copy(update={"content": _replace_block(message.content, index, block)})


def copy_message_content[MessageT: HistoryMessage](message: MessageT) -> MessageT:
    return message.model_copy(deep=True)


def message_body(message: HistoryMessage) -> str | JSONObject | list[FormalBlock]:
    """Read the presented body without exposing reasoning credentials or calls."""
    from util.assistant_content import reply_body_text

    if not isinstance(message, AssistantReplyMessage):
        return message.content
    if message.presentation is not None:
        return message.presentation
    parts = [part for part in message.parts if isinstance(part, ReplyBodyPart)]
    if all(isinstance(block, TextBlock) for part in parts for block in part.blocks):
        return reply_body_text(message.parts)
    result: list[FormalBlock] = []
    for part in parts:
        if part.separator:
            result.append(TextBlock(text=part.separator))
        result.extend(part.blocks)
    return result


def content_blocks_to_plain_text(blocks: Sequence[FormalBlock]) -> str:
    texts: list[str] = []
    for block in blocks:
        if isinstance(block, TextBlock):
            texts.append(block.text)
        elif isinstance(block, StructuredDataBlock):
            texts.append(json.dumps(block.data, ensure_ascii=False, allow_nan=False))
        else:
            media_type = "image" if isinstance(block, ImageBlock) else "audio" if isinstance(block, AudioBlock) else "video"
            texts.append(TOOL_MEDIA_REFERENCE_TEMPLATE.format(
                media_type=media_type, media_id=block.media_id or "unassigned", source_path=block.source_path or "unknown",
            ))
    return "\n".join(texts)


def message_to_plain_text(message: HistoryMessage, *, include_tool_metadata: bool = False) -> str:
    if isinstance(message, ToolResultMessage):
        blocks = tool_result_blocks(message) if include_tool_metadata else [
            *message.content, *(block for embedded in message.embedded_messages for block in embedded_blocks(embedded)),
        ]
        return content_blocks_to_plain_text(blocks)
    body = message_body(message)
    if isinstance(body, str):
        return body
    if isinstance(body, dict):
        return json.dumps(body, ensure_ascii=False, allow_nan=False)
    return content_blocks_to_plain_text(body)
