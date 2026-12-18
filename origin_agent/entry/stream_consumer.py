"""StreamConsumer — LLM 流 → 前端的唯一桥接层。

封装 LLM 流式响应的增量消费、content/reasoning/tool_call/tool_call_delta
分发、usage 绂计、取消检查和迭代器安全关闭。

主 loop 与 multi-agent worker 均经由此处转发流式增量到前端，
确保"流式 → 前端"路径统一为一条。
"""

from __future__ import annotations

import asyncio
import logging
import time
from http import HTTPStatus
from typing import Any, Awaitable, Callable, TYPE_CHECKING

from system.llm_clients import ManagedLLMClient
from entity.error import LLMAPIStatusError
from entity.puretype import MessageMetrics, ToolCallDelta, ToolCallRequest, Usage
from entity.puretype_after import LLMResponse
from abstract.llm.history_context import HistoryContext
from entity.history_type import History, ReplyPart, ReplyToolCallPart, index_tool_pairs
from util.assistant_content import reply_body_text, reply_reasoning_text, reply_display_parts
from entity.constant import (
    LLM_STREAM_IDLE_TIMEOUT,
    STREAM_READ_CANCEL_CLEANUP_TIMEOUT,
)

if TYPE_CHECKING:
    from interface.agent_sink import IAgentSink

logger = logging.getLogger(__name__)


def _bounded_provider_log_text(value: str | None) -> str | None:
    # 每个诊断文本字段最多保留 4096 个字符，长值明确标记截断。
    limit = 4096
    if value is not None and len(value) > limit:
        return value[:limit] + " [truncated]"
    return value


def report_stream_failure(
    error: Exception, *, session_id: str, character_name: str, stream_id: str,
    for_system_status: bool = False,
) -> str:
    if isinstance(error, LLMAPIStatusError):
        # 运行日志保留选定的诊断字段，%r 转义换行，不展开 SDK 异常链。
        logger.error(
            "LLM request rejected | session=%s character=%s stream=%s http_status=%d "
            "provider_type=%s provider_code=%s param=%r request_id=%s provider_message=%r",
            session_id, character_name, stream_id, error.status_code,
            error.provider_type, error.provider_code, _bounded_provider_log_text(error.param),
            error.request_id, _bounded_provider_log_text(error.provider_message),
        )
        status = f"HTTP {error.status_code}"
        if not for_system_status:
            return status

        # 自由文本只进入模型不可见的系统状态；认证相关说明可能回显凭据。
        if error.provider_message and error.status_code not in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
            message = " ".join(error.provider_message.split())
            limit = 1024  # 气泡中最多保留的错误说明字符数。
            if len(message) > limit:
                message = message[:limit] + " [truncated]"
            if message:
                status = f"{status}: {message}"
        details = [
            f"{label}: {value}" for label, value in (
                ("type", error.provider_type),
                ("code", error.provider_code),
                ("request ID", error.request_id),
            ) if value
        ]
        return f"{status} ({'; '.join(details)})" if details else status
    logger.error(
        "LLM stream failed | session=%s character=%s stream=%s",
        session_id, character_name, stream_id, exc_info=error,
    )
    return str(error) or type(error).__name__


class _StreamToolCalls:
    def __init__(self, occupied: frozenset[str]) -> None:
        self.occupied = occupied
        self.by_index: dict[int, str] = {}
        self.by_id: dict[str, int] = {}
        self.discarded: set[int] = set()
        self.completed: dict[str, ToolCallRequest] = {}
        self.published: dict[str, None] = {}

    def _check_id(self, call_id: str) -> None:
        if not call_id.strip() or call_id in self.occupied:
            raise ValueError(f"Invalid or occupied streamed tool call ID: {call_id!r}")

    def accept_delta(self, delta: ToolCallDelta) -> ToolCallDelta | None:
        index = delta.index
        if index in self.discarded:
            raise ValueError(f"Tool update at discarded stream index {index}")
        call_id = delta.id or self.by_index.get(index)
        if not call_id:
            return None
        self._check_id(call_id)
        if self.by_index.get(index, call_id) != call_id or self.by_id.get(call_id, index) != index:
            raise ValueError(f"Conflicting streamed tool call ID at index {index}")
        self.by_index[index] = call_id
        self.by_id[call_id] = index
        return delta if delta.id else delta.model_copy(update={"id": call_id})

    def accept_call(self, call: ToolCallRequest) -> bool:
        self._check_id(call.id)
        index = self.by_id.get(call.id)
        if index is not None and index in self.discarded:
            raise ValueError(f"Discarded tool call returned as completed: {call.id!r}")
        previous = self.completed.get(call.id)
        if previous is not None:
            if previous != call:
                raise ValueError(f"Conflicting completed tool call: {call.id!r}")
            return False
        self.completed[call.id] = call
        return True

    def discard_attempt(self, indices: tuple[int, ...]) -> list[str]:
        ids: list[str] = []
        for index in indices:
            if index in self.discarded:
                raise ValueError(f"Tool index already discarded: {index}")
            call_id = self.by_index.get(index)
            if call_id is not None and call_id in self.completed:
                raise ValueError(f"Cannot discard completed tool call: {call_id!r}")
            self.discarded.add(index)
            if call_id is not None and call_id in self.published:
                self.published.pop(call_id)
                ids.append(call_id)
        return ids

    def finish(self, calls: list[ToolCallRequest], parts: list[ReplyPart] | None) -> None:
        call_ids = [call.id for call in calls]
        if len(set(call_ids)) != len(call_ids) or set(call_ids) != self.completed.keys():
            raise ValueError("Terminal tool calls do not match completed stream calls")
        if any(call_id not in self.completed for index, call_id in self.by_index.items() if index not in self.discarded):
            raise ValueError("Model stream ended with an unresolved tool call")
        if parts is not None and [part.id for part in parts if isinstance(part, ReplyToolCallPart)] != call_ids:
            raise ValueError("Terminal tool call parts do not match completed stream calls")


class StreamConsumer:
    """消费一条 LLM 流式响应，边收边推送增量到前端。

    每个 LLM 调用创建一次 ``consume()``。
    接收独立依赖（llm / sink / character_name / cancel_event），本身不绑定任何 loop 类型。
    """

    def __init__(
        self,
        sink: IAgentSink,
        cancel_event: asyncio.Event,
    ) -> None:
        self._sink = sink
        self._cancel_event = cancel_event
        # 最近一次当前流部分结果；强制取消时由 consume() 在传播前写入。
        self._last_partial: LLMResponse | None = None

    async def consume(
        self,
        session_id: str,
        history: History,
        tools: list[dict[str, Any]] | None,
        stream_id: str,
        *,
        character_name: str,
        llm: ManagedLLMClient,
        context: HistoryContext | None = None,
        on_first_chunk: Callable[[str], Awaitable[None]] | None = None,
        require_tool_call: bool = False,
        occupied_tool_call_ids: frozenset[str] | None = None,
        ) -> tuple[LLMResponse, bool]:
        """Return the aggregated response and whether it has complete usage to record."""
        ev = self._cancel_event

        content: str = ""
        reasoning_content: str = ""
        stream_calls = _StreamToolCalls(
            frozenset(index_tool_pairs(tuple(history.iter_messages())))
            if occupied_tool_call_ids is None else occupied_tool_call_ids
        )
        finish_reason: str = "stop"
        usage: Usage | None = None
        stream_finished = False
        completed_response: LLMResponse | None = None
        parts: list[ReplyPart] | None = None
        reply_source: str | None = None
        first_chunk_seen: bool = False

        # 总输出只取首末到达时间，独立于可能交错的思考和正文区间。
        output_start_ts: float | None = None
        output_end_ts: float | None = None
        streamed_names: dict[int, str] = {}
        streamed_argument_indices: set[int] = set()
        reasoning_start_ts: float | None = None
        reasoning_end_ts: float | None = None
        content_start_ts: float | None = None
        content_end_ts: float | None = None

        self._last_partial = None
        stream = llm.chat_stream(
            history, tools=tools, character=character_name,
            context=context,
            require_tool_call=require_tool_call,
        )
        idle_timeout = LLM_STREAM_IDLE_TIMEOUT
        next_task: asyncio.Task | None = None
        cancel_waiter: asyncio.Task | None = None
        primary_error: BaseException | None = None
        try:
            while True:
                # 三路竞速：下一块流数据 / 用户取消事件 / 空闲超时。
                # 取消事件一旦置位立即退出，不依赖 task.cancel() 打断阻塞的网络读取；
                # 超时与用户取消不共享 CancelledError 边界。
                next_task = asyncio.ensure_future(stream.__anext__())
                cancel_waiter = asyncio.ensure_future(ev.wait())
                done, _pending = await asyncio.wait(
                    {next_task, cancel_waiter},
                    timeout=idle_timeout,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if not done:
                    raise RuntimeError(
                        f"LLM stream idle timeout: no data received for {idle_timeout}s"
                    )

                if cancel_waiter in done:
                    # 同时读到流结束时保留此前已消费的用量，普通数据块仍让取消优先。
                    stream_finished = (
                        next_task in done and not next_task.cancelled()
                        and isinstance(next_task.exception(), StopAsyncIteration)
                    )
                    # 用户取消：停止当前读取，最终化统一由 finally 负责。
                    next_task.cancel()
                    break
                cancel_waiter.cancel()
                await asyncio.wait({cancel_waiter})

                try:
                    chunk = next_task.result()
                except StopAsyncIteration:
                    stream_finished = True
                    stream_calls.finish(
                        completed_response.tool_calls if completed_response is not None else list(stream_calls.completed.values()),
                        completed_response.reply_parts if completed_response is not None else parts,
                    )
                    break

                if chunk.error:
                    if chunk.error_code is not None:
                        raise LLMAPIStatusError(chunk.error, status_code=chunk.error_code)
                    raise RuntimeError(chunk.error)

                received_at = time.monotonic()
                if not first_chunk_seen:
                    first_chunk_seen = True
                    if on_first_chunk is not None:
                        try:
                            await on_first_chunk(stream_id)
                        except Exception:
                            logger.warning(
                                "Failed to mark first LLM stream chunk | session=%s stream=%s",
                                session_id,
                                stream_id,
                                exc_info=True,
                            )

                content_delta = chunk.content_delta
                reasoning_delta = chunk.reasoning_delta
                if chunk.completed_response is not None:
                    completed_response = chunk.completed_response
                    # Terminal-only providers and citations can add text at completion.
                    # The terminal display snapshot below restores order and annotations.
                    if completed_response.content.startswith(content):
                        content_delta = completed_response.content[len(content):]
                    summary = completed_response.reasoning_content or ""
                    if summary.startswith(reasoning_content):
                        reasoning_delta = summary[len(reasoning_content):]

                if content_delta:
                    if content_start_ts is None:
                        content_start_ts = received_at
                    content_end_ts = received_at
                    content += content_delta

                if reasoning_delta:
                    if reasoning_start_ts is None:
                        reasoning_start_ts = received_at
                    reasoning_end_ts = received_at
                    reasoning_content += reasoning_delta

                if chunk.completed_response is None and (
                    content_delta or reasoning_delta or chunk.reply_part is not None
                ):
                    await self._sink.emit_stream_delta(
                        session_id, stream_id, delta=content_delta or "", reasoning_delta=reasoning_delta or "",
                        character_name=character_name, reply_part=chunk.reply_part,
                    )

                discarded = stream_calls.discard_attempt(chunk.discarded_tool_call_indices)
                if discarded:
                    await self._sink.emit_tool_calls_discarded(session_id, stream_id, discarded)

                # 按调用位置计时，不依赖展示绑定；重复的工具名和结束通知不延长区间。
                tool_output = False
                fragment = chunk.tool_call_delta or chunk.unbound_tool_delta
                if fragment is not None:
                    if fragment.args_delta:
                        streamed_argument_indices.add(fragment.index)
                        tool_output = True
                    if fragment.name and streamed_names.get(fragment.index) != fragment.name:
                        streamed_names[fragment.index] = fragment.name
                        tool_output = True

                if chunk.tool_call_delta is not None:
                    delta = stream_calls.accept_delta(chunk.tool_call_delta)
                    if delta is not None:
                        stream_calls.published[delta.id] = None
                        await self._sink.emit_stream_delta(
                            session_id, stream_id, tool_call_delta=delta, character_name=character_name,
                        )

                calls = list(chunk.completed_response.tool_calls) if chunk.completed_response else []
                if chunk.tool_call is not None:
                    calls.append(chunk.tool_call)
                new_calls = [call for call in calls if stream_calls.accept_call(call)]
                if chunk.completed_response is not None:
                    stream_calls.finish(chunk.completed_response.tool_calls, chunk.completed_response.reply_parts)
                for call in new_calls:
                    # 部分提供商只在完整调用中交付工具名或参数。
                    index = stream_calls.by_id.get(call.id)
                    if index is None or streamed_names.get(index) != call.name or (
                        call.arguments and index not in streamed_argument_indices
                    ):
                        tool_output = True
                    stream_calls.published[call.id] = None
                    await self._sink.emit_stream_delta(
                        session_id, stream_id, tool_call=call, character_name=character_name,
                    )

                if content_delta or reasoning_delta or tool_output:
                    if output_start_ts is None:
                        output_start_ts = received_at
                    output_end_ts = received_at

                if chunk.usage is not None:
                    usage = chunk.usage
                if chunk.reply_parts is not None:
                    parts = chunk.reply_parts
                    reply_source = chunk.source

                if chunk.finish_reason:
                    finish_reason = chunk.finish_reason
        except asyncio.CancelledError as error:
            primary_error = error
            self._last_partial = LLMResponse(
                content=content,
                tool_calls=[],
                finish_reason="cancelled",
                reasoning_content=reasoning_content or None,
                usage=usage if usage is not None else Usage(),
                metrics=None,
            )
            raise
        except BaseException as error:
            primary_error = error
            raise
        finally:
            failures: list[BaseException] = []
            try:
                handle = stream.begin_close()
                await handle.wait(timeout=STREAM_READ_CANCEL_CLEANUP_TIMEOUT)
            except BaseException as error:
                failures.append(error)
            for task in (cancel_waiter, next_task):
                if task is None:
                    continue
                try:
                    if not task.done():
                        task.cancel()
                    await asyncio.wait({task})
                    if not task.cancelled():
                        error = task.exception()
                        if error is not None and not isinstance(error, StopAsyncIteration):
                            if error is not primary_error and all(error is not item for item in failures):
                                failures.append(error)
                except BaseException as error:
                    if all(error is not item for item in failures):
                        failures.append(error)
            if (primary_error is not None or failures or ev.is_set()) and stream_calls.published:
                try:
                    await self._sink.emit_tool_calls_discarded(session_id, stream_id, list(stream_calls.published))
                except BaseException as error:
                    failures.append(error)
            if failures:
                if primary_error is not None and all(primary_error is not item for item in failures):
                    failures.insert(0, primary_error)
                if len(failures) == 1:
                    raise failures[0]
                raise BaseExceptionGroup("LLM stream consumption and cleanup failed", failures) from None

        if ev.is_set():
            finish_reason = "cancelled"

        if stream_finished and usage is None:
            logger.warning(
                "LLM provider did not return token usage for streaming response.",
            )
        response_usage = usage if usage is not None else Usage()

        # 计算计时数据
        reasoning_duration_ms = 0
        if reasoning_start_ts is not None and reasoning_end_ts is not None:
            reasoning_duration_ms = int((reasoning_end_ts - reasoning_start_ts) * 1000)

        content_duration_ms = 0
        if content_start_ts is not None and content_end_ts is not None:
            content_duration_ms = int((content_end_ts - content_start_ts) * 1000)

        output_seconds = 0.0
        if output_start_ts is not None and output_end_ts is not None:
            output_seconds = output_end_ts - output_start_ts
        completion_tokens = response_usage.completion_tokens
        tokens_per_second = 0.0
        if output_seconds > 0 and completion_tokens > 0:
            tokens_per_second = round(completion_tokens / output_seconds, 2)

        metrics = MessageMetrics(
            reasoning_duration_ms=reasoning_duration_ms,
            content_duration_ms=content_duration_ms,
            completion_tokens=completion_tokens,
            tokens_per_second=tokens_per_second,
        )

        if completed_response is not None and stream_finished and not ev.is_set():
            response = completed_response.model_copy(update={"metrics": metrics})
        else:
            clean_terminal = stream_finished and not ev.is_set()
            if clean_terminal and parts is not None:
                content = reply_body_text(parts)
                reasoning_content = reply_reasoning_text(parts) or ""
            response = LLMResponse(
                content=content, tool_calls=list(stream_calls.completed.values()) if clean_terminal else [],
                finish_reason=finish_reason, reply_parts=parts if clean_terminal else None,
                source=reply_source if clean_terminal else None,
                reasoning_content=reasoning_content or None, usage=response_usage, metrics=metrics,
            )
        # 部分回复不保留未提交的工具调用或可用于回放的签名。
        self._last_partial = response.model_copy(update={"tool_calls": [], "reply_parts": None, "source": None})
        reply_parts = reply_display_parts(response.reply_parts)
        if reply_parts is not None:
            await self._sink.emit_stream_delta(
                session_id, stream_id, character_name=character_name, reply_parts=reply_parts,
            )
        return response, stream_finished and usage is not None

    def partial_result(self, *, finish_reason: str = "cancelled") -> LLMResponse | None:
        """返回当前已显示内容的快照（完整 tool_calls 之前的部分）。

        用于强制中断时保留用户已看到的部分文字；不伪造未完成的工具调用。
        无已收到内容时返回 None。
        """
        snapshot = self._last_partial
        if snapshot is None:
            return None
        return snapshot.model_copy(update={"finish_reason": finish_reason})
