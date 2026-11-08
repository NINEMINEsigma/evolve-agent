"""多模态消息工具 — 供 AgentLoop 使用。

共享正式内容展示、请求媒体快照、能力判断和描述转发。
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict, deque
from pydantic import BaseModel
from typing import * # type: ignore

from entity.messages import AudioBlock, BaseMessage, CharacterConversationMessage, History, ImageBlock, MessageBlock, StructuredDataBlock, TextBlock, ToolResultMessage, VideoBlock, validate_formal_blocks
from entity.puretype import MessageContent, Role, ModalityCapability, ModalityDescriptionResult
from entity.error import ModalityForwardUnavailableError
from entity.constant import (
    FORWARDED_AUDIO_TAG,
    FORWARDED_VISION_TAG,
    FORWARDED_VIDEO_TAG,
    SESSION_MEDIA_PLACEHOLDER_TEMPLATE,
)
from entry.history_media import HistoryMediaOccurrence, project_media_item
from interface.modality_capability_system import IModalityCapabilitySystem
from interface.runtime_system import IRuntimeSystem
from system.templates import read_template
from util.message_content import copy_message_content, iter_message_blocks, replace_message_block
from system.lifecycle import requires_lifecycle_propagation
from system.modality_capability import (
    resolve_active_model_base_url,
    wrap_forwarded_description,
)

if TYPE_CHECKING:
    from entry.base_agent_loop import ToolContext

logger = logging.getLogger(__name__)


def is_content_block_error(exc: Exception) -> bool:
    """检测异常是否由 unsupported content blocks（如图片/音频/视频）引起。"""
    return any(k in str(exc).lower() for k in [
        "image_url",
        "input_audio",
        "video_url",
        "content type",
        "content block",
        "unsupported",
        "invalid content",
        "multimodal",
        "vision",
        "audio",
        "video",
    ])


class PreparedMultimodalRequest(BaseModel):
    """每请求固定的消息视图；原 History 和媒体载荷保持不变。"""

    messages: list[BaseMessage]
    last_user_message: CharacterConversationMessage | None
    source_history: History
    source_session_id: str

    @classmethod
    def capture(
        cls,
        messages: list[BaseMessage],
        history: History,
        session_id: str,
        last_user_message: CharacterConversationMessage | None,
        character_name: str
        ) -> PreparedMultimodalRequest:
        copied: list[BaseMessage] = []
        last_user: CharacterConversationMessage | None = None
        for message in messages:
            if not message.is_visible_to(character_name):
                continue
            snapshot = copy_message_content(message)
            copied.append(snapshot)
            if message is last_user_message:
                if not isinstance(snapshot, CharacterConversationMessage):
                    raise TypeError("Last user message must be a conversation message")
                last_user = snapshot
        return cls(
            messages=copied, last_user_message=last_user,
            source_history=history, source_session_id=session_id,
        )


def _raise_media_preparation_error(error: BaseExceptionGroup) -> NoReturn:
    """保留原错误类型与完整失败树，兼容现有模型请求的错误出口。"""
    if requires_lifecycle_propagation(error):
        raise error
    leaves: list[BaseException] = []
    pending: list[BaseException] = [error]
    while pending:
        member = pending.pop()
        if isinstance(member, BaseExceptionGroup):
            pending.extend(reversed(member.exceptions))
        else:
            leaves.append(member)
    if any(not isinstance(leaf, Exception) for leaf in leaves):
        raise error
    if len(leaves) == 1:
        raise leaves[0] from error
    if all(isinstance(leaf, ModalityForwardUnavailableError) for leaf in leaves):
        raise ModalityForwardUnavailableError("\n".join(str(leaf) for leaf in leaves)) from error
    details = "; ".join(f"{type(leaf).__name__}: {leaf}" for leaf in leaves)
    # 所有叶均为Exception时，标准库自动构造ExceptionGroup，保留原成员树。
    raise BaseExceptionGroup(f"Media preparation failed: {details}", error.exceptions) from error


def _capture_media_request(
    messages: list[BaseMessage],
    context: ToolContext,
    *,
    last_user_message: CharacterConversationMessage | None
    ) -> PreparedMultimodalRequest:
    """Capture media and its source identities before the first await."""
    runtime = context.app.get_system(IRuntimeSystem)
    runtime.require_running()
    if context.loop.is_interrupted():
        raise asyncio.CancelledError
    original_last_user = context.loop.history.last_user_message
    uses_history_last_user = last_user_message is not None and last_user_message is original_last_user
    original_history = list(context.loop.history.iter_messages())
    context.loop.ensure_media_identity()
    if uses_history_last_user:
        last_user_message = context.loop.history.last_user_message
    # 旧共享媒体引用拆分时，同步重连源视图，后续工具回环仍持有正式 History 对象。
    canonical: dict[int, deque[BaseMessage]] = defaultdict(deque)
    for previous, current in zip(original_history, context.loop.history.iter_messages()):
        canonical[id(previous)].append(current)
    for index, message in enumerate(messages):
        replacements = canonical.get(id(message))
        if replacements:
            replacement = replacements.popleft()
            messages[index] = replacement
            if message is last_user_message:
                if not isinstance(replacement, CharacterConversationMessage):
                    raise TypeError("Last user message must be a conversation message")
                last_user_message = replacement
    return PreparedMultimodalRequest.capture(
        messages, context.loop.history, context.session_id,
        last_user_message, context.character_name,
    )


async def prepare_main_multimodal_request(
    messages: list[BaseMessage], context: ToolContext, *,
    last_user_message: CharacterConversationMessage | None,
) -> PreparedMultimodalRequest:
    request = _capture_media_request(messages, context, last_user_message=last_user_message)
    return await _prepare_media_request(
        request, context, tool_only=False, commit_description=context.loop.commit_media_description,
    )


async def prepare_tool_media_request(
    messages: list[BaseMessage], context: ToolContext, *,
    last_user_message: CharacterConversationMessage | None,
) -> PreparedMultimodalRequest:
    request = _capture_media_request(messages, context, last_user_message=last_user_message)
    return await _prepare_media_request(
        request, context, tool_only=True, commit_description=context.loop.commit_media_description,
    )


async def _prepare_media_request(
    request: PreparedMultimodalRequest, context: ToolContext, *, tool_only: bool,
    commit_description: Callable[[str, History, str, str], bool],
) -> PreparedMultimodalRequest:
    runtime = context.app.get_system(IRuntimeSystem)
    runtime.require_running()
    if context.loop.is_interrupted():
        raise asyncio.CancelledError
    model_name, _, profile = resolve_active_model_base_url(context)
    system = context.app.get_system(IModalityCapabilitySystem)
    occurrences = [
        HistoryMediaOccurrence(
            history_index=message_index, block_index=block_index,
            location=location, message=message, block=block,
        )
        for message_index, message in enumerate(request.messages)
        if not tool_only or isinstance(message, ToolResultMessage)
        for block_index, (location, block) in enumerate(iter_message_blocks(message))
        if isinstance(block, (ImageBlock, AudioBlock, VideoBlock))
    ]
    has_enabled_media = any(occurrence.block.send_multimodal for occurrence in occurrences)
    capability: ModalityCapability | None = None
    if has_enabled_media and profile is not None and model_name:
        capability = await system.ensure_modality_capability(context)
    placeholder: str | None = None

    async def prepare_media_block(occurrence: HistoryMediaOccurrence) -> MessageBlock:
        nonlocal placeholder
        block = occurrence.block
        runtime.require_running()
        if context.loop.is_interrupted():
            raise asyncio.CancelledError
        tool_path = occurrence.message.role == Role.TOOL
        if isinstance(block, ImageBlock):
            media_type = "image"
            tag = FORWARDED_VISION_TAG
            supported = capability.vision if tool_path and capability is not None else capability.user_vision if capability is not None else False
        elif isinstance(block, AudioBlock):
            media_type = "audio"
            tag = FORWARDED_AUDIO_TAG
            supported = capability.audio if tool_path and capability is not None else capability.user_audio if capability is not None else False
        else:
            media_type = "video"
            tag = FORWARDED_VIDEO_TAG
            supported = capability.video if tool_path and capability is not None else capability.user_video if capability is not None else False
        if block.send_multimodal and (supported or profile is None or not model_name):
            return block
        if block.forward_result_verified and block.forward_result_content and block.forward_result_content.strip():
            return TextBlock(text=wrap_forwarded_description(block.forward_result_content, tag))
        result = (
            await system.describe_media_block(context, profile, block)
            if profile is not None else ModalityDescriptionResult(status="unavailable", reason="no_reference")
        )
        runtime.require_running()
        if context.loop.is_interrupted():
            raise asyncio.CancelledError
        if result.status == "success":
            if result.description is None or not result.description.strip() or result.reason is not None:
                raise RuntimeError("Invalid successful media description result")
            # 网络等待可并发，候选保存与原块更新仍在本事件循环中同步完成。
            commit_description(
                request.source_session_id, request.source_history, block.media_id, result.description,
            )
            return TextBlock(text=wrap_forwarded_description(result.description, tag))
        if result.status != "unavailable" or result.reason is None or result.description is not None:
            raise RuntimeError("Invalid unavailable media description result")
        if block.send_multimodal:
            raise ModalityForwardUnavailableError(
                f"Active model does not support {media_type} on this message path and forwarding is unavailable "
                f"({result.reason}). Configure a usable reference Profile or switch to a supporting model."
            )
        if placeholder is None:
            placeholder = read_template(SESSION_MEDIA_PLACEHOLDER_TEMPLATE)
        source = project_media_item(occurrence).source_path
        text = (
            placeholder.replace("{{media_type}}", media_type)
            .replace("{{media_id}}", block.media_id)
            .replace("{{source_path}}", source or "unknown")
            .replace("{{reason}}", result.reason)
        )
        return TextBlock(text=text)

    if not occurrences:
        runtime.require_running()
        if context.loop.is_interrupted():
            raise asyncio.CancelledError
        return request

    media_tasks: dict[tuple[int, int], asyncio.Task[MessageBlock]] = {}
    try:
        async with asyncio.TaskGroup() as group:
            for occurrence in occurrences:
                media_tasks[(occurrence.history_index, occurrence.block_index)] = group.create_task(
                    prepare_media_block(occurrence), name=f"prepare-media-{occurrence.block.media_id}",
                )
            interrupt_task = group.create_task(context.loop.cancel_event.wait(), name="media-preparation-interrupt")
            try:
                pending = set(media_tasks.values())
                while pending:
                    await asyncio.wait([*pending, interrupt_task], return_when=asyncio.FIRST_COMPLETED)
                    if interrupt_task.done() or context.loop.is_interrupted():
                        raise asyncio.CancelledError
                    completed = {task for task in pending if task.done()}
                    for task in completed:
                        # TaskGroup不会因单项取消自动取消兄弟，由父协程升级为整批取消。
                        if task.cancelled():
                            raise asyncio.CancelledError
                        # 普通失败只由TaskGroup收集，避免同一异常又从组主体抛出。
                        if task.exception() is None:
                            task.result()
                    pending.difference_update(completed)
            finally:
                if not interrupt_task.done():
                    interrupt_task.cancel()
    except BaseExceptionGroup as error:
        _raise_media_preparation_error(error)

    runtime.require_running()
    if context.loop.is_interrupted():
        raise asyncio.CancelledError
    for occurrence in occurrences:
        message = request.messages[occurrence.history_index]
        replacement = media_tasks[(occurrence.history_index, occurrence.block_index)].result()
        updated = replace_message_block(message, occurrence.location, replacement)
        request.messages[occurrence.history_index] = updated
        if request.last_user_message is message:
            if not isinstance(updated, CharacterConversationMessage):
                raise TypeError("Last user message must be a conversation message")
            request.last_user_message = updated
    runtime.require_running()
    if context.loop.is_interrupted():
        raise asyncio.CancelledError
    return request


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
    validate_formal_blocks((block,))
    return json.dumps(
        {key: value for key, value in block.data.items() if not key.startswith("_")},
        ensure_ascii=False, allow_nan=False,
    )


def content_to_text(content: MessageContent|dict[str, Any]|list[MessageBlock]|None) -> str:
    """Project formal text literally, structured data by display policy, and media by reference."""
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


def content_to_log_text(content: MessageContent | dict[str, Any] | list[MessageBlock] | None) -> str:
    """仅供日志使用的多模态文本视图；不改变前端或 LLM 的内容转换。"""
    if content is None or isinstance(content, str):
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
    content: MessageContent | dict[str, Any] | list[MessageBlock] | None,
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


def blocks_from_dicts(blocks: list[dict[str, Any]]) -> list[MessageBlock]:
    """将 list[dict] 转换为 list[MessageBlock]，供 edit_session_message 和 _append 共用。"""
    result: list[MessageBlock] = []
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
    raw = message.content
    if isinstance(message, ToolResultMessage):
        if not isinstance(raw, list):
            raise TypeError("Tool display content must be a formal block list")
        if len(raw) == 1 and isinstance(raw[0], StructuredDataBlock):
            return _structured_display_text(raw[0])
        return [
            {"type": "text", "text": _structured_display_text(block)}
            if isinstance(block, StructuredDataBlock) else block.as_object()
            for block in raw
        ]
    serialized = content_to_serializable(raw)
    return content_to_text(serialized) if isinstance(serialized, dict) else serialized


def content_to_serializable(content: str | dict[str, Any] | list[MessageBlock]) -> str | dict[str, Any] | list[dict[str, Any]]:
    """将 content 序列化为前端可用的 str | dict | list[dict]，供编辑响应使用。"""
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        return content
    return [b.as_object() if isinstance(b, MessageBlock) else b for b in content]
