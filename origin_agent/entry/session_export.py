"""离线导出的协作式结构复制与纯投影计算，不读取 live Loop。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import time
from collections.abc import Callable, Generator, Iterator
from typing import Any

from entity.constant import (
    SESSION_EXPORT_COPY_BATCH_NODES, SESSION_EXPORT_COPY_SLICE_SECONDS,
    SESSION_EXPORT_HISTORY_MAX_BYTES, SESSION_EXPORT_MAX_MESSAGES,
    SESSION_EXPORT_MAX_NODES, SESSION_EXPORT_MAX_ROWS,
    SESSION_EXPORT_READ_CHUNK_BYTES, SESSION_EXPORT_STRUCTURE_MAX_DEPTH,
)
from entity.messages import (
    AudioBlock, BaseMessage, CharacterConversationMessage, CharacterMessage,
    CharacterSystemMessage, EmbeddedUserMessage, ImageBlock, MediaBlock, ModTextBlock,
    StructuredDataBlock, SystemStatusMessage, TextBlock, ToolResultMessage, VideoBlock,
)
from entity.puretype import MessageMetrics, SessionExportHistorySnapshot, ToolCallMeta
from entity.context_extension import ContextExtensionBlock, require_context_extension_block
from entity.puretype import AnswerPart, AssistantContent, PresentedAssistantContent, CallPosition, ReasoningPart, TextFragment
from entity.error import (
    SessionExportBusyError,
    SessionExportChangedError,
    SessionExportError,
    SessionExportLimitError,
    SessionExportTimeoutError,
)
from entity.puretype_after import SessionExportHistorySource
from entry.history_projection import project_history_content_rows

logger = logging.getLogger(__name__)


class _CopyBudget:
    """有方法的单请求复制预算，不是纯数据模型。"""

    def __init__(self) -> None:
        self.nodes = 0
        self.text_lower_bound = 0

    def visit(
        self,
        value: Any,
        depth: int
        ) -> None:
        self.nodes += 1
        if self.nodes > SESSION_EXPORT_MAX_NODES:
            raise SessionExportLimitError(
                f"Structure nodes {self.nodes} exceed {SESSION_EXPORT_MAX_NODES}"
            )
        if depth > SESSION_EXPORT_STRUCTURE_MAX_DEPTH:
            raise SessionExportLimitError("History structure nesting limit exceeded")
        if isinstance(value, str):
            self.text_lower_bound += len(value)
            if self.text_lower_bound > SESSION_EXPORT_HISTORY_MAX_BYTES:
                raise SessionExportLimitError("History text exceeds byte budget lower bound")


def _copy_value(value: Any, budget: _CopyBudget) -> Generator[None, None, Any]:
    """显式迭代栈；容器逐项复制，不展开整个大数组或 dict。"""
    holder: list[Any] = []
    # 每个 frame 持有迭代器、目标容器、深度和源容器身份。
    stack: list[tuple[
        Iterator[tuple[Any, Any]],
        list | dict | StructuredDataBlock | EmbeddedUserMessage,
        int, int | None,
    ]] = [
        (iter(((None, value),)), holder, 0, None)
    ]
    active: set[int] = set()
    while stack:
        iterator, target, depth, identity = stack[-1]
        try:
            key, current = next(iterator)
        except StopIteration:
            stack.pop()
            if identity is not None:
                active.remove(identity)
            continue
        budget.visit(current, depth)
        if isinstance(target, dict):
            if not isinstance(key, str):
                raise SessionExportError("unsupported_history", "History object keys must be strings")
            budget.visit(key, depth)
        copied: Any
        if type(current) is dict or type(current) is list:
            if id(current) in active:
                raise SessionExportError("unsupported_history", "Cyclic History content is not supported")
            copied = {} if type(current) is dict else []
            children = iter(current.items()) if type(current) is dict else enumerate(current)
            active.add(id(current))
            stack.append((children, copied, depth + 1, id(current)))
        elif type(current) is StructuredDataBlock:
            if id(current) in active:
                raise SessionExportError("unsupported_history", "Cyclic History content is not supported")
            copied = current.model_copy(update={"data": {}})
            active.add(id(current))
            stack.append((iter((("data", current.data),)), copied, depth + 1, id(current)))
            if current.forward_result_content is not None:
                budget.visit(current.forward_result_content, depth)
        elif type(current) is EmbeddedUserMessage:
            if id(current) in active:
                raise SessionExportError("unsupported_history", "Cyclic History content is not supported")
            copied = current.model_copy(update={
                "content": [], "visible_characters": None, "response_characters": None,
            })
            active.add(id(current))
            children = iter((
                ("content", current.content),
                ("visible_characters", current.visible_characters),
                ("response_characters", current.response_characters),
            ))
            stack.append((children, copied, depth + 1, id(current)))
            for text in (current.role.value, current.character_name, current.source, current.timestamp):
                budget.visit(text, depth)
        elif type(current) in (TextBlock, ModTextBlock, ImageBlock, AudioBlock, VideoBlock):
            # 这些块的声明字段为不可变标量或 tuple[str, ...]。
            copied = current.model_copy()
            if isinstance(current, TextBlock):
                budget.visit(current.text, depth)
            elif isinstance(current, ImageBlock):
                budget.visit(current.image_url, depth)
            elif isinstance(current, AudioBlock):
                budget.visit(current.data, depth)
            else:
                budget.visit(current.video_url, depth)
            if isinstance(current, ModTextBlock):
                budget.visit(current.mod_name, depth)
                budget.visit(current.resource_session_id, depth)
                for character in current.visible_characters:
                    budget.visit(character, depth)
            if current.forward_result_content:
                budget.visit(current.forward_result_content, depth)
            if isinstance(current, MediaBlock):
                for field in (
                    current.media_id, current.send_multimodal, current.source_path,
                    current.source_tool_call_id, current.forward_result_verified,
                ):
                    budget.visit(field, depth)
        elif current is None or type(current) in (str, int, float, bool):
            if isinstance(current, float) and not math.isfinite(current):
                raise SessionExportError("unsupported_history", "Non-finite History number")
            copied = current
        else:
            raise SessionExportError("unsupported_history", "Unsupported History content type")
        if isinstance(target, list):
            target.append(copied)
        elif isinstance(target, dict):
            target[key] = copied
        elif isinstance(target, StructuredDataBlock):
            if key != "data":
                raise SessionExportError("unsupported_history", "Unsupported structured data field")
            target.data = copied
        elif key == "content":
            target.content = copied
        elif key == "visible_characters":
            target.visible_characters = copied
        elif key == "response_characters":
            target.response_characters = copied
        else:
            raise SessionExportError("unsupported_history", "Unsupported embedded message field")
        yield None
    return holder[0]


def _copy_fragments(fragments: list[TextFragment], budget: _CopyBudget) -> Generator[None, None, list[TextFragment]]:
    result = []
    for fragment in fragments:
        budget.visit(fragment.text, 2)
        annotations = yield from _copy_value(fragment.annotations, budget)
        attributes = yield from _copy_value(fragment.attributes, budget)
        result.append(fragment.model_copy(update={"annotations": annotations, "attributes": attributes}))
    return result


def _copy_assistant(content: AssistantContent, budget: _CopyBudget) -> Generator[None, None, AssistantContent]:
    budget.visit(content.source, 0)
    parts = []
    for part in content.parts:
        budget.visit(part, 1)
        attributes = yield from _copy_value(part.attributes, budget)
        budget.visit(part.reference, 1)
        if isinstance(part, AnswerPart):
            fragments = yield from _copy_fragments(part.fragments, budget)
            budget.visit(part.phase, 1)
            budget.visit(part.separator, 1)
            parts.append(part.model_copy(update={"fragments": fragments, "attributes": attributes}))
        elif isinstance(part, ReasoningPart):
            text = yield from _copy_fragments(part.text, budget)
            summary = yield from _copy_fragments(part.summary, budget)
            budget.visit(part.encrypted, 1)
            budget.visit(part.signature, 1)
            parts.append(part.model_copy(update={"text": text, "summary": summary, "attributes": attributes}))
        elif isinstance(part, CallPosition):
            budget.visit(part.call_id, 1)
            parts.append(part.model_copy(update={"attributes": attributes}))
        else:
            raise SessionExportError("unsupported_history", "Unknown assistant part")
    if isinstance(content, PresentedAssistantContent):
        presentation = yield from _copy_value(content.presentation, budget)
        return content.model_copy(update={"parts": parts, "presentation": presentation})
    return content.model_copy(update={"parts": parts})


def _copy_context_extension_blocks(
    blocks: list[ContextExtensionBlock], budget: _CopyBudget,
) -> Generator[None, None, list[ContextExtensionBlock]]:
    if type(blocks) is not list:
        raise SessionExportError("unsupported_history", "Context extension blocks must be a list")
    budget.visit(blocks, 0)
    copied: list[ContextExtensionBlock] = []
    for value in blocks:
        try:
            block = require_context_extension_block(value)
        except (TypeError, ValueError):
            raise SessionExportError("unsupported_history", "Invalid context extension block") from None
        budget.visit(block, 1)
        budget.visit(block.stored_tag, 2)
        budget.visit(block.stored_text, 2)
        copied.append(block.model_copy())
        yield None
    return copied


def _copy_messages(messages: tuple[BaseMessage, ...]) -> Generator[None, None, tuple[BaseMessage, ...]]:
    budget = _CopyBudget()
    result: list[BaseMessage] = []
    known = (
        BaseMessage, SystemStatusMessage, CharacterMessage, CharacterSystemMessage,
        CharacterConversationMessage, ToolResultMessage,
    )
    for message in messages:
        if type(message) not in known:
            raise SessionExportError("unsupported_history", "Unsupported History message type")
        budget.visit(message, 0)
        if isinstance(message.content, AssistantContent):
            content = yield from _copy_assistant(message.content, budget)
        else:
            content = yield from _copy_value(message.content, budget)
        mod_fixators = yield from _copy_value(message.mod_fixators, budget)
        copied = message.model_copy(update={"content": content, "mod_fixators": mod_fixators})
        if isinstance(message, ToolResultMessage):
            embedded = yield from _copy_value(message.embedded_messages, budget)
            meta = message.call_meta
            if meta is not None:
                if type(meta) is not ToolCallMeta:
                    raise SessionExportError("unsupported_history", "Unsupported tool call metadata type")
                budget.visit(meta, 0)
                for field in (
                    meta.application_time, meta.application_time_ms, meta.approval_duration_ms,
                    meta.invocation_start_offset_ms, meta.invocation_duration_ms, meta.end_time_offset_ms,
                ):
                    budget.visit(field, 1)
                meta = meta.model_copy()
            budget.visit(message.is_error, 0)
            budget.visit(message.tool_call_id, 0)
            copied = copied.model_copy(update={
                "embedded_messages": embedded, "call_meta": meta, "is_error": message.is_error,
            })
        if isinstance(message, CharacterConversationMessage):
            visible = yield from _copy_value(message.visible_characters, budget)
            response = yield from _copy_value(message.response_characters, budget)
            calls = None
            if message.tool_calls is not None:
                calls = []
                for call in message.tool_calls:
                    budget.visit(call, 0)
                    args = yield from _copy_value(call.arguments, budget)
                    calls.append(call.model_copy(update={"arguments": args}))
                    yield None
            fixed = yield from _copy_context_extension_blocks(message.message_suffix, budget)
            dynamic = yield from _copy_context_extension_blocks(message.dynamic_message_suffix, budget)
            copied = copied.model_copy(update={
                "visible_characters": visible, "response_characters": response,
                "tool_calls": calls, "message_suffix": fixed, "dynamic_message_suffix": dynamic,
            })
            if message.reasoning:
                budget.visit(message.reasoning, 0)
        result.append(copied)
        yield None
    return tuple(result)


async def capture_export_messages(
    messages: tuple[BaseMessage, ...], assert_unchanged: Callable[[], None],
) -> tuple[BaseMessage, ...]:
    if len(messages) > SESSION_EXPORT_MAX_MESSAGES:
        raise SessionExportLimitError("History message limit exceeded")
    generator = _copy_messages(messages)
    started = time.monotonic()
    count = 0
    assert_unchanged()
    while True:
        try:
            next(generator)
        except StopIteration as complete:
            assert_unchanged()
            return complete.value
        count += 1
        if count >= SESSION_EXPORT_COPY_BATCH_NODES or (
            time.monotonic() - started >= SESSION_EXPORT_COPY_SLICE_SECONDS
        ):
            assert_unchanged()
            await asyncio.sleep(0)
            assert_unchanged()
            count = 0
            started = time.monotonic()


def export_history_digest(
    source: SessionExportHistorySource,
    metrics: dict[int, MessageMetrics],
    check: Callable[[], None] = lambda: None
    ) -> str:
    """只在线程池处理已隔离模型，按 UTF-8 字节增量核算。"""
    digest = hashlib.sha256()
    digest.update(source.fallback_character.encode("utf-8"))
    digest.update(b"\n")
    size = 0
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    payloads = (
        message.model_dump(mode="json", serialize_as_any=True)
        for message in source.messages
    )
    for payload in payloads:
        check()
        for part in encoder.iterencode(payload):
            # iterencode 对大字符串可能产生单个大块，编码时继续分块。
            for offset in range(0, len(part), SESSION_EXPORT_READ_CHUNK_BYTES):
                check()
                chunk = part[offset:offset + SESSION_EXPORT_READ_CHUNK_BYTES].encode("utf-8")
                size += len(chunk)
                if size > SESSION_EXPORT_HISTORY_MAX_BYTES:
                    raise SessionExportLimitError("History JSON byte limit exceeded")
                digest.update(chunk)
        digest.update(b"\n")
    for index, value in sorted(metrics.items()):
        check()
        part = f"{index}:".encode() + value.model_dump_json().encode("utf-8")
        size += len(part)
        if size > SESSION_EXPORT_HISTORY_MAX_BYTES:
            raise SessionExportLimitError("History metrics byte limit exceeded")
        digest.update(part)
        digest.update(b"\n")
    return digest.hexdigest()


def project_export_history(
    source: SessionExportHistorySource,
    metrics: dict[int, MessageMetrics],
    check: Callable[[], None] = lambda: None
    ) -> SessionExportHistorySnapshot:
    digest = export_history_digest(source, metrics, check)
    rows = project_history_content_rows(
        list(source.messages), 0, source.history_count, source.fallback_character, metrics,
    )
    check()
    if len(rows) > SESSION_EXPORT_MAX_ROWS:
        raise SessionExportLimitError("History projection row limit exceeded")
    return SessionExportHistorySnapshot(
        loop_instance_id=source.loop_instance_id, export_epoch=source.export_epoch,
        history_digest=digest, history_count=source.history_count, rows=rows,
    )
