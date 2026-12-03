"""离线导出的协作式结构复制与纯投影计算，不读取 live Loop。"""

from __future__ import annotations

import asyncio
import hashlib
import json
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
from entity.error import SessionExportError, SessionExportLimitError
from entity.history_type import (
    AssistantReplyMessage, AudioBlock, ContextExtensionBlock, EmbeddedUserMessage, FormalBlock,
    HistoryMessage, ImageBlock, IMediaBlock, ReasoningPart, ReplyBodyPart, ReplyPart, ReplyToolCallPart,
    StructuredDataBlock, SystemPromptMessage, SystemStatusMessage, TextBlock, ToolCallMeta,
    ToolResultMessage, UserMessage, VideoBlock,
)
from entity.puretype import MessageMetrics, SessionExportHistorySnapshot
from entity.puretype_after import SessionExportHistorySource
from entry.history_projection import project_history_content_rows


class _CopyBudget:
    """有方法的单请求复制预算，不是纯数据模型。"""

    def __init__(self) -> None:
        self.nodes = 0
        self.text_lower_bound = 0

    def visit(self, value: object, depth: int) -> None:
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

    def scalars(self, depth: int, *values: object) -> None:
        for value in values:
            if value is not None and type(value) not in (str, int, bool):
                raise SessionExportError("unsupported_history", "Unsupported History field value")
            self.visit(value, depth)


def _copy_json[T](value: T, budget: _CopyBudget, depth: int) -> Generator[None, None, T]:
    """Copy JSON with an explicit stack, one entry at a time."""
    holder: list[Any] = []
    stack: list[tuple[Iterator[tuple[Any, Any]], list | dict, int, int | None]] = [
        (iter(((None, value),)), holder, depth, None),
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
            if type(key) is not str:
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
        elif current is None or type(current) in (str, int, float, bool):
            if isinstance(current, float) and not math.isfinite(current):
                raise SessionExportError("unsupported_history", "Non-finite History number")
            copied = current
        else:
            raise SessionExportError("unsupported_history", "Unsupported History JSON value")
        if isinstance(target, list):
            target.append(copied)
        else:
            target[key] = copied
        yield None
    return holder[0]


def _copy_list[T](
    values: list[T], budget: _CopyBudget, depth: int,
    copy_item: Callable[[T, _CopyBudget, int], Generator[None, None, T]],
) -> Generator[None, None, list[T]]:
    if type(values) is not list:
        raise SessionExportError("unsupported_history", "History field must be a list")
    budget.visit(values, depth)
    result: list[T] = []
    yield None
    for value in values:
        result.append((yield from copy_item(value, budget, depth + 1)))
    return result


def _copy_text(text: str, budget: _CopyBudget, depth: int) -> Generator[None, None, str]:
    if type(text) is not str:
        raise SessionExportError("unsupported_history", "History field must be a string")
    budget.visit(text, depth)
    yield None
    return text


def _copy_audience(
    values: list[str] | None, budget: _CopyBudget, depth: int,
) -> Generator[None, None, list[str] | None]:
    if values is None:
        budget.visit(None, depth)
        return None
    return (yield from _copy_list(values, budget, depth, _copy_text))


def _copy_text_block(block: TextBlock, budget: _CopyBudget, depth: int) -> Generator[None, None, TextBlock]:
    if type(block) is not TextBlock:
        raise SessionExportError("unsupported_history", "Unsupported History text block type")
    budget.visit(block, depth)
    budget.scalars(depth + 1, block.kind, block.text, block.refused)
    yield None
    return block.model_copy()


def _copy_block(block: FormalBlock, budget: _CopyBudget, depth: int) -> Generator[None, None, FormalBlock]:
    if isinstance(block, TextBlock):
        return (yield from _copy_text_block(block, budget, depth))
    budget.visit(block, depth)
    if type(block) is StructuredDataBlock:
        budget.scalars(depth + 1, block.kind)
        if type(block.data) is not dict:
            raise SessionExportError("unsupported_history", "History structured data must be an object")
        data = yield from _copy_json(block.data, budget, depth + 1)
        return block.model_copy(update={"data": data})
    if type(block) is ImageBlock:
        budget.scalars(depth + 1, block.kind, block.image_url)
    elif type(block) is AudioBlock:
        budget.scalars(depth + 1, block.kind, block.data, block.format)
    elif type(block) is VideoBlock:
        budget.scalars(depth + 1, block.kind, block.video_url)
    else:
        raise SessionExportError("unsupported_history", "Unsupported History block type")
    _visit_media_metadata(block, budget, depth + 1)
    yield None
    return block.model_copy()


def _visit_media_metadata(block: IMediaBlock, budget: _CopyBudget, depth: int) -> None:
    budget.scalars(
        depth, block.media_id, block.send_multimodal, block.source_path, block.source_tool_call_id,
        block.forward_result_content, block.forward_result_verified,
    )


def _copy_reply_part(part: ReplyPart, budget: _CopyBudget, depth: int) -> Generator[None, None, ReplyPart]:
    budget.visit(part, depth)
    field_depth = depth + 1
    if type(part) is ReplyBodyPart:
        budget.scalars(field_depth, part.kind, part.reference, part.phase, part.separator)
        blocks = yield from _copy_list(part.blocks, budget, field_depth, _copy_block)
        return part.model_copy(update={"blocks": blocks})
    if type(part) is ReasoningPart:
        # 不透明推理数据仅用于内部摘要，不会写入公开阅读行。
        budget.scalars(field_depth, part.kind, part.encrypted, part.signature, part.reference, part.index)
        text = yield from _copy_list(part.text, budget, field_depth, _copy_text_block)
        summary = yield from _copy_list(part.summary, budget, field_depth, _copy_text_block)
        return part.model_copy(update={"text": text, "summary": summary})
    if type(part) is ReplyToolCallPart:
        budget.scalars(field_depth, part.kind, part.id, part.name, part.reference)
        if type(part.arguments) not in (dict, str):
            raise SessionExportError("unsupported_history", "Unsupported History tool arguments type")
        arguments = yield from _copy_json(part.arguments, budget, field_depth)
        return part.model_copy(update={"arguments": arguments})
    raise SessionExportError("unsupported_history", "Unsupported History reply part type")


def _copy_extension(
    extension: ContextExtensionBlock, budget: _CopyBudget, depth: int,
) -> Generator[None, None, ContextExtensionBlock]:
    if type(extension) is not ContextExtensionBlock:
        raise SessionExportError("unsupported_history", "Unsupported History context extension type")
    budget.visit(extension, depth)
    budget.scalars(depth + 1, extension.tag, extension.text)
    budget.visit(extension.mode, depth + 1)
    try:
        copied = ContextExtensionBlock(tag=extension.tag, text=extension.text, mode=extension.mode)
    except (TypeError, ValueError):
        raise SessionExportError("unsupported_history", "Invalid History context extension") from None
    yield None
    return copied


def _copy_embedded(
    message: EmbeddedUserMessage, budget: _CopyBudget, depth: int,
) -> Generator[None, None, EmbeddedUserMessage]:
    if type(message) is not EmbeddedUserMessage:
        raise SessionExportError("unsupported_history", "Unsupported History embedded message type")
    budget.visit(message, depth)
    field_depth = depth + 1
    budget.scalars(field_depth, message.character_name, message.source, message.timestamp)
    content = yield from _copy_list(message.content, budget, field_depth, _copy_block)
    visible = yield from _copy_audience(message.visible_characters, budget, field_depth)
    response = yield from _copy_audience(message.response_characters, budget, field_depth)
    return message.model_copy(update={
        "content": content, "visible_characters": visible, "response_characters": response,
    })


def _copy_tool_meta(meta: ToolCallMeta | None, budget: _CopyBudget, depth: int) -> ToolCallMeta | None:
    budget.visit(meta, depth)
    if meta is None:
        return None
    if type(meta) is not ToolCallMeta:
        raise SessionExportError("unsupported_history", "Unsupported tool call metadata type")
    budget.scalars(
        depth + 1, meta.application_time, meta.application_time_ms, meta.approval_duration_ms,
        meta.invocation_start_offset_ms, meta.invocation_duration_ms, meta.end_time_offset_ms,
    )
    return meta.model_copy()


def _copy_message(message: HistoryMessage, budget: _CopyBudget) -> Generator[None, None, HistoryMessage]:
    if type(message) not in (AssistantReplyMessage, UserMessage, ToolResultMessage, SystemPromptMessage, SystemStatusMessage):
        raise SessionExportError("unsupported_history", "Unsupported History message type")
    budget.visit(message, 0)
    budget.scalars(1, message.kind, message.character_name)
    if isinstance(message, AssistantReplyMessage):
        budget.scalars(1, message.source)
        parts = yield from _copy_list(message.parts, budget, 1, _copy_reply_part)
        presentation = message.presentation
        if isinstance(presentation, list):
            presentation = yield from _copy_list(presentation, budget, 1, _copy_block)
        elif presentation is None or type(presentation) in (str, dict):
            presentation = yield from _copy_json(presentation, budget, 1)
        else:
            raise SessionExportError("unsupported_history", "Unsupported History presentation type")
        visible = yield from _copy_audience(message.visible_characters, budget, 1)
        response = yield from _copy_audience(message.response_characters, budget, 1)
        return message.model_copy(update={
            "parts": parts, "presentation": presentation,
            "visible_characters": visible, "response_characters": response,
        })
    content = yield from _copy_list(message.content, budget, 1, _copy_block)
    if isinstance(message, UserMessage):
        budget.scalars(1, message.mod_keywords_processed)
        visible = yield from _copy_audience(message.visible_characters, budget, 1)
        response = yield from _copy_audience(message.response_characters, budget, 1)
        extensions = yield from _copy_list(message.context_extensions, budget, 1, _copy_extension)
        return message.model_copy(update={
            "content": content, "context_extensions": extensions,
            "visible_characters": visible, "response_characters": response,
        })
    if isinstance(message, ToolResultMessage):
        budget.scalars(1, message.is_error, message.tool_call_id)
        embedded = yield from _copy_list(message.embedded_messages, budget, 1, _copy_embedded)
        meta = _copy_tool_meta(message.call_meta, budget, 1)
        return message.model_copy(update={"content": content, "embedded_messages": embedded, "call_meta": meta})
    return message.model_copy(update={"content": content})


def _copy_messages(messages: tuple[HistoryMessage, ...]) -> Generator[None, None, tuple[HistoryMessage, ...]]:
    budget = _CopyBudget()
    result: list[HistoryMessage] = []
    for message in messages:
        result.append((yield from _copy_message(message, budget)))
        yield None
    return tuple(result)


async def capture_export_messages(
    messages: tuple[HistoryMessage, ...], assert_unchanged: Callable[[], None],
) -> tuple[HistoryMessage, ...]:
    if len(messages) > SESSION_EXPORT_MAX_MESSAGES:
        raise SessionExportLimitError("History message limit exceeded")
    generator = _copy_messages(messages)
    started = time.monotonic()
    count = 0
    assert_unchanged()
    try:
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
    finally:
        generator.close()


def export_history_digest(
    source: SessionExportHistorySource,
    metrics: dict[int, MessageMetrics],
    check: Callable[[], None] = lambda: None,
) -> str:
    """只在线程池处理已隔离模型，按 UTF-8 字节增量核算。"""
    digest = hashlib.sha256()
    digest.update(source.fallback_character.encode("utf-8"))
    digest.update(b"\n")
    size = 0
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    for message in source.messages:
        check()
        payload = message.model_dump(mode="json", serialize_as_any=True)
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
    check: Callable[[], None] = lambda: None,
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
