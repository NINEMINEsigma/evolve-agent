"""Display and edit projections of formal message content."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from entity.messages import AudioBlock, BaseMessage, FormalBlock, ImageBlock, MessageBlock, StructuredDataBlock, TextBlock, ToolResultMessage, VideoBlock
from entity.puretype import AssistantContent, PresentedAssistantContent, MessageContent
from util.assistant_content import answer_text
from util.message_content import single_text_block_text


def _strip_internal_fields(text: str) -> str:
    """Preserve the existing generic JSON-string display policy."""
    stripped = text.lstrip()
    if not stripped or stripped[0] != "{":
        return text
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return text
    if not isinstance(parsed, dict):
        return text
    filtered = {
        k: v for k, v in parsed.items()
        if not k.startswith("_")
    }
    return json.dumps(filtered, ensure_ascii=False)


def _structured_display_text(block: StructuredDataBlock) -> str:
    return json.dumps(
        {key: value for key, value in block.data.items() if not key.startswith("_")},
        ensure_ascii=False, allow_nan=False,
    )


def content_to_text(content: MessageContent|dict[str, Any]|list[MessageBlock]|AssistantContent|None) -> str:
    """Project formal text literally, structured data by display policy, and media by reference."""
    if isinstance(content, PresentedAssistantContent):
        return content_to_text(content.presentation)
    if isinstance(content, AssistantContent):
        return answer_text(content)
    if content is None:
        return ""
    if isinstance(content, str):
        return _strip_internal_fields(content)
    if isinstance(content, dict):
        # SP-3: 原生 dict 工具结果——json.dumps 后过滤 _ 前缀字段
        return _strip_internal_fields(json.dumps(content, ensure_ascii=False))
    else:
        parts: list[str] = []
        for block in content:
            if isinstance(block, TextBlock):
                parts.append(block.to_text())
            elif isinstance(block, StructuredDataBlock):
                parts.append(_structured_display_text(block))
            elif isinstance(block, ImageBlock):
                parts.append("[image]")
            elif isinstance(block, AudioBlock):
                parts.append("[audio]")
            elif isinstance(block, VideoBlock):
                parts.append("[video]")
            elif isinstance(block, dict):
                btype = block.get("type")
                if btype == "text":
                    parts.append(_strip_internal_fields(str(block.get("text", ""))))
                elif btype == "image_url":
                    parts.append("[image]")
                elif btype == "input_audio":
                    parts.append("[audio]")
                elif btype == "video_url":
                    parts.append("[video]")
        return "\n".join(parts)


def message_body_text(message: BaseMessage) -> str:
    """Project readable body text without interpreting literal text as JSON."""
    content = message.get_content()
    return content if isinstance(content, str) else content_to_text(content)


def content_to_log_text(content: MessageContent | dict[str, Any] | list[MessageBlock] | AssistantContent | None) -> str:
    """仅供日志使用的多模态文本视图；不改变前端或 LLM 的内容转换。"""
    if content is None or isinstance(content, (str, AssistantContent)):
        return content_to_text(content)

    blocks = content if isinstance(content, list) else [content]
    parts: list[str] = []
    for block in blocks:
        if isinstance(block, (TextBlock, StructuredDataBlock, ImageBlock, AudioBlock, VideoBlock)):
            parts.append(content_to_text([block]))
        elif isinstance(block, dict):
            btype = block.get("type")
            if btype == "text":
                parts.append(_strip_internal_fields(str(block.get("text", ""))))
            elif btype == "image_url":
                parts.append("[image]")
            elif btype == "input_audio":
                parts.append("[audio]")
            elif btype == "video_url":
                parts.append("[video]")
            else:
                parts.append("[unknown block]")
        else:
            parts.append("[unknown block]")
    return "\n".join(parts)


def summarize_message_for_log(
    content: MessageContent | dict[str, Any] | list[MessageBlock] | AssistantContent | None,
    max_text_len: int | None = 300,
) -> str:
    """以占位符记录多模态块；默认保留原有的 300 字符预览长度。

    max_text_len=None 供原本没有字符限制的日志入口使用。
    """
    summary = content_to_log_text(content)
    if max_text_len is None or len(summary) <= max_text_len:
        return summary
    return summary[:max_text_len] + "..."


_ALLOWED_BLOCK_TYPES: tuple[str, ...] = ("text", "image_url", "input_audio", "video_url")


def validate_content_blocks(blocks: list[Any]) -> str | None:
    """严格校验 content block 数组，供动态端点 HTTP 入口层使用。

    遍历 blocks，任一不合法立即返回英文错误描述字符串（含 block 索引），
    全部合法返回 None。与 ``blocks_from_dicts`` 共享 block 格式约定，
    但校验比解析更严格——解析器对缺字段做兜底，校验器要求必填字段齐全。

    对额外未知字段宽容（前向兼容），不做校验。
    """
    for i, block in enumerate(blocks):
        if not isinstance(block, dict):
            return f"block[{i}]: must be an object"
        btype = block.get("type")
        if btype not in _ALLOWED_BLOCK_TYPES:
            allowed = ", ".join(_ALLOWED_BLOCK_TYPES)
            return f"block[{i}]: unsupported type {btype!r}, allowed: {allowed}"
        if btype == "text":
            if "text" not in block or not isinstance(block["text"], str):
                return f"block[{i}]: 'text' field must be a string"
        elif btype == "image_url":
            url_block = block.get("image_url")
            if not isinstance(url_block, dict) or not str(url_block.get("url", "")):
                return f"block[{i}]: 'image_url.url' must be a non-empty string"
        elif btype == "input_audio":
            audio_block = block.get("input_audio")
            if not isinstance(audio_block, dict) or not str(audio_block.get("data", "")):
                return f"block[{i}]: 'input_audio.data' must be a non-empty string"
        elif btype == "video_url":
            url_block = block.get("video_url")
            if not isinstance(url_block, dict) or not str(url_block.get("url", "")):
                return f"block[{i}]: 'video_url.url' must be a non-empty string"
    return None


def blocks_from_dicts(blocks: list[dict[str, Any]]) -> list[FormalBlock]:
    """Convert wire blocks to formal blocks for message writes and edits."""
    result: list[FormalBlock] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "text":
            result.append(TextBlock(text=str(block.get("text", ""))))
        elif btype == "image_url":
            image_url_block = block.get("image_url")
            if isinstance(image_url_block, dict):
                result.append(
                    ImageBlock(image_url=str(image_url_block.get("url", ""))),
                )
            else:
                result.append(ImageBlock(image_url=str(image_url_block or "")))
        elif btype == "input_audio":
            input_audio_block = block.get("input_audio")
            if isinstance(input_audio_block, dict):
                raw_data = str(input_audio_block.get("data", ""))
                # 兼容 data URL 格式：剥离 `data:audio/{format};base64,` 前缀，内部统一存裸 base64
                if raw_data.startswith("data:audio/") and ";base64," in raw_data:
                    raw_data = raw_data.split(";base64,", 1)[1]
                result.append(AudioBlock(
                    data=raw_data,
                    format=str(input_audio_block.get("format", "wav")),
                ))
        elif btype == "video_url":
            video_url_block = block.get("video_url")
            if isinstance(video_url_block, dict):
                result.append(
                    VideoBlock(video_url=str(video_url_block.get("url", ""))),
                )
            else:
                result.append(VideoBlock(video_url=str(video_url_block or "")))
    return result


def extract_tool_call_meta(
    message: ToolResultMessage,
) -> dict[str, Any] | None:
    """Project independently stored metadata without inspecting body text."""
    return message.call_meta.model_dump(mode="json") if message.call_meta is not None else None


def extract_tool_embedded_messages(
    message: ToolResultMessage,
) -> list[dict[str, Any]] | None:
    """Serialize embedded formal blocks only at the display boundary."""
    messages: list[dict[str, Any]] = [
        {
            "role": embedded.role.value,
            "character_name": embedded.character_name,
            "source": embedded.source,
            "timestamp": embedded.timestamp,
            "content": [block.as_object() for block in embedded.content],
            "visible_characters": list(embedded.visible_characters) if embedded.visible_characters is not None else None,
            "response_characters": list(embedded.response_characters) if embedded.response_characters is not None else None,
        }
        for embedded in message.embedded_messages
    ]
    return messages or None


def project_message_display_content(message: BaseMessage) -> MessageContent:
    """Keep tool media intact and internal fields out of UI without changing Provider input."""
    if isinstance(message, ToolResultMessage):
        raw = message.content
        if len(raw) == 1 and isinstance(raw[0], StructuredDataBlock):
            return _structured_display_text(raw[0])
        return [
            {"type": "text", "text": _structured_display_text(block)}
            if isinstance(block, StructuredDataBlock) else block.as_object()
            for block in raw
        ]
    serialized = content_to_serializable(message.content)
    return content_to_text(serialized) if isinstance(serialized, dict) else serialized


def content_to_serializable(
    content: list[FormalBlock] | PresentedAssistantContent | AssistantContent,
) -> str | dict[str, Any] | list[dict[str, Any]]:
    """Serialize the formal body for display and editing."""
    blocks: Sequence[MessageBlock]
    if isinstance(content, PresentedAssistantContent):
        presentation = content.presentation
        if isinstance(presentation, (str, dict)):
            return presentation
        blocks = presentation
    elif isinstance(content, AssistantContent):
        return answer_text(content)
    elif isinstance(content, list):
        blocks = content
    else:
        raise TypeError("Unsupported stored message content")
    if not blocks:
        return ""
    text = single_text_block_text(blocks)
    if text is not None:
        return text
    return [
        {"type": "text", "text": _structured_display_text(block)}
        if isinstance(block, StructuredDataBlock) else block.as_object()
        for block in blocks
    ]
