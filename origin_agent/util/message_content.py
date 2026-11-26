"""Strict wire conversion and location-aware operations on formal content."""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence

from entity.constant import TOOL_CALL_META_PREFIX, TOOL_MEDIA_REFERENCE_TEMPLATE
from entity.messages import (
    AudioBlock,
    BaseMessage,
    CharacterConversationMessage,
    EmbeddedUserMessage,
    FormalBlock,
    ImageBlock,
    MediaBlock,
    MessageBlock,
    ModTextBlock,
    StructuredDataBlock,
    TextBlock,
    ToolResultMessage,
    VideoBlock,
)
from entity.puretype import AssistantContent, PresentedAssistantContent, MessageContent
from entity.puretype_after import MessageBlockLocation


def text_content_blocks(text: str) -> list[FormalBlock]:
    """Store nonempty plain text as a block and empty text as no blocks."""
    return [TextBlock(text=text)] if text else []


def single_text_block_text(blocks: Sequence[MessageBlock]) -> str | None:
    """Read plain text only from a one-block body with no mod content."""
    if len(blocks) == 1:
        block = blocks[0]
        if isinstance(block, TextBlock) and not isinstance(block, ModTextBlock):
            return block.text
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


def parse_content_blocks(content: MessageContent) -> list[MessageBlock]:
    """Accept only the four supported wire forms, preserving their order."""
    if isinstance(content, str):
        return [TextBlock(text=content)]
    if not isinstance(content, list):
        raise TypeError("Wire content must be a string or a list")
    blocks: list[MessageBlock] = []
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


def iter_message_blocks(message: BaseMessage) -> Iterator[tuple[MessageBlockLocation, MessageBlock]]:
    """Traverse stored bodies, excluding generated headers and metadata."""
    body = message.content.presentation if isinstance(message.content, PresentedAssistantContent) else message.content
    if isinstance(body, list):
        for block_index, block in enumerate(body):
            yield MessageBlockLocation(block_index=block_index), block
    if isinstance(message, ToolResultMessage):
        for message_index, embedded in enumerate(message.embedded_messages):
            for block_index, block in enumerate(embedded.content):
                yield MessageBlockLocation(
                    block_index=block_index, embedded_message_index=message_index,
                ), block


def _copy_embedded_message(message: EmbeddedUserMessage) -> EmbeddedUserMessage:
    return message.model_copy(update={
        "content": [block.model_copy(deep=True) for block in message.content],
        "visible_characters": list(message.visible_characters) if message.visible_characters is not None else None,
        "response_characters": list(message.response_characters) if message.response_characters is not None else None,
    })


def copy_message_content(message: BaseMessage) -> BaseMessage:
    """Copy mutable content while retaining every concrete formal block type."""
    content = message.content
    copied_content: list[MessageBlock] | AssistantContent
    if isinstance(content, list):
        copied_content = [block.model_copy(deep=True) for block in content]
    elif isinstance(content, AssistantContent):
        copied_content = content.model_copy(deep=True)
    else:
        raise TypeError("Unsupported stored message content")
    copied = message.model_copy(update={
        "content": copied_content,
        "mod_fixators": [block.model_copy(deep=True) for block in message.mod_fixators],
    })
    if isinstance(message, CharacterConversationMessage) and isinstance(copied, CharacterConversationMessage):
        copied.tool_calls = [call.model_copy(deep=True) for call in message.tool_calls] if message.tool_calls else None
        copied.visible_characters = list(message.visible_characters) if message.visible_characters is not None else None
        copied.response_characters = list(message.response_characters) if message.response_characters is not None else None
    if isinstance(message, ToolResultMessage) and isinstance(copied, ToolResultMessage):
        copied.call_meta = message.call_meta.model_copy() if message.call_meta is not None else None
        copied.embedded_messages = [_copy_embedded_message(item) for item in message.embedded_messages]
    return copied


def _validate_index(index: int, size: int) -> None:
    if type(index) is not int:
        raise TypeError("Content positions must be integers")
    if index < 0 or index >= size:
        raise IndexError("Content position is outside the message")


def replace_message_block(
    message: BaseMessage,
    location: MessageBlockLocation,
    block: MessageBlock,
) -> BaseMessage:
    """Copy only the addressed containers; leave unrelated instances shared."""
    if location.embedded_message_index is None:
        body = message.content.presentation if isinstance(message.content, PresentedAssistantContent) else message.content
        if not isinstance(body, list):
            raise TypeError("A block location requires a formal content list")
        _validate_index(location.block_index, len(body))
        content = list(body)
        content[location.block_index] = block
        if isinstance(message.content, PresentedAssistantContent):
            return message.model_copy(update={"content": message.content.model_copy(update={"presentation": content})})
        return message.model_copy(update={"content": content})
    if not isinstance(message, ToolResultMessage):
        raise TypeError("Only tool results may contain embedded user messages")
    _validate_index(location.embedded_message_index, len(message.embedded_messages))
    embedded_messages = list(message.embedded_messages)
    embedded = embedded_messages[location.embedded_message_index]
    _validate_index(location.block_index, len(embedded.content))
    content = list(embedded.content)
    content[location.block_index] = block
    embedded_messages[location.embedded_message_index] = embedded.model_copy(update={"content": content})
    return message.model_copy(update={"embedded_messages": embedded_messages})


def _block_to_plain_text(block: MessageBlock) -> str:
    if isinstance(block, (TextBlock, StructuredDataBlock)):
        return block.to_text()
    if isinstance(block, MediaBlock):
        if isinstance(block, ImageBlock):
            media_type = "image"
        elif isinstance(block, AudioBlock):
            media_type = "audio"
        elif isinstance(block, VideoBlock):
            media_type = "video"
        else:
            raise TypeError("Unsupported formal media block")
        return TOOL_MEDIA_REFERENCE_TEMPLATE.format(
            media_type=media_type, media_id=block.media_id or "unassigned",
            source_path=block.source_path or "unknown",
        )
    raise TypeError("Unsupported formal content block")


def content_blocks_to_plain_text(blocks: Sequence[MessageBlock]) -> str:
    """Project stored blocks to text without serializing media payloads."""
    return "\n".join(_block_to_plain_text(block) for block in blocks)


def message_to_plain_text(message: BaseMessage, *, include_tool_metadata: bool = False) -> str:
    """Project text without serializing media payloads or embedded wire data."""
    content = message.content if isinstance(message, ToolResultMessage) else message.get_content()
    if isinstance(content, list):
        parts = [_block_to_plain_text(block) for block in content]
    elif isinstance(content, str):
        parts = [content]
    elif isinstance(content, dict):
        parts = [json.dumps(content, ensure_ascii=False, allow_nan=False)]
    else:
        raise TypeError("Unsupported message content")
    if isinstance(message, ToolResultMessage):
        if include_tool_metadata and message.call_meta is not None:
            parts.append(TOOL_CALL_META_PREFIX + json.dumps(
                message.call_meta.model_dump(mode="json"), ensure_ascii=False, allow_nan=False,
            ))
        for embedded in message.embedded_messages:
            parts.extend(_block_to_plain_text(block) for block in embedded.as_content_blocks())
    return "\n".join(parts)
