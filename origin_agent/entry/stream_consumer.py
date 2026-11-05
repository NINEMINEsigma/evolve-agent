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
from typing import Any, Awaitable, Callable, TYPE_CHECKING

from system.llm_clients import ManagedLLMClient
from entity.puretype import LLMResponse, Usage, ToolCallRequest, MessageMetrics
from entity.messages import BaseMessage, CharacterConversationMessage
from entity.constant import (
    LLM_STREAM_IDLE_TIMEOUT,
    STREAM_READ_CANCEL_CLEANUP_TIMEOUT,
)

if TYPE_CHECKING:
    from interface.agent_sink import IAgentSink

logger = logging.getLogger(__name__)


class StreamConsumer:
    """消费一条 LLM 流式响应，边收边推送增量到前端。

    每个 LLM 调用创建一次 ``consume()``。
    接收独立依赖（llm / sink / character_name / cancel_event），本身不绑定任何 loop 类型。
    """

    def __init__(
        self,
        sink: IAgentSink,
        character_name: str,
        cancel_event: asyncio.Event,
    ) -> None:
        self._sink = sink
        self._character_name = character_name
        self._cancel_event = cancel_event
        # 最近一次当前流部分结果；强制取消时由 consume() 在传播前写入。
        self._last_partial: LLMResponse | None = None

    async def consume(
        self,
        session_id: str,
        messages: list[BaseMessage],
        tools: list[dict[str, Any]] | None,
        stream_id: str,
        *,
        llm: ManagedLLMClient,
        last_user_message: CharacterConversationMessage | None = None,
        on_first_chunk: Callable[[str], Awaitable[None]] | None = None,
        require_tool_call: bool = False
        ) -> LLMResponse:
        """消费流式响应，返回聚合后的 LLMResponse。"""
        ev = self._cancel_event

        content: str = ""
        reasoning_content: str = ""
        tool_calls: list[ToolCallRequest] = []
        finish_reason: str = "stop"
        usage_dict: dict[str, int] = {
            "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
        }
        first_chunk_seen: bool = False

        # 计时变量 — 基于 time.monotonic() 增量到达时间记录
        reasoning_start_ts: float | None = None
        reasoning_end_ts: float | None = None
        content_start_ts: float | None = None
        content_end_ts: float | None = None

        self._last_partial = None
        stream = llm.chat_stream(
            messages, tools=tools, character=self._character_name,
            last_user_message=last_user_message,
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
                    # 用户取消：停止当前读取，最终化统一由 finally 负责。
                    next_task.cancel()
                    break
                cancel_waiter.cancel()
                await asyncio.wait({cancel_waiter})

                try:
                    chunk = next_task.result()
                except StopAsyncIteration:
                    break

                if chunk.error:
                    raise RuntimeError(chunk.error)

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

                if chunk.content_delta:
                    if content_start_ts is None:
                        content_start_ts = time.monotonic()
                    content_end_ts = time.monotonic()
                    content += chunk.content_delta
                    await self._sink.emit_stream_delta(
                        session_id, stream_id,
                        delta=chunk.content_delta,
                        character_name=self._character_name,
                    )

                if chunk.reasoning_delta:
                    if reasoning_start_ts is None:
                        reasoning_start_ts = time.monotonic()
                    reasoning_end_ts = time.monotonic()
                    reasoning_content += chunk.reasoning_delta
                    await self._sink.emit_stream_delta(
                        session_id, stream_id,
                        reasoning_delta=chunk.reasoning_delta,
                        character_name=self._character_name,
                    )

                if chunk.tool_call_delta:
                    await self._sink.emit_stream_delta(
                        session_id, stream_id,
                        tool_call_delta=chunk.tool_call_delta,
                        character_name=self._character_name,
                    )

                if chunk.tool_call:
                    tool_calls.append(chunk.tool_call)
                    await self._sink.emit_stream_delta(
                        session_id, stream_id,
                        tool_call=chunk.tool_call,
                        character_name=self._character_name,
                    )

                if chunk.usage:
                    usage_dict["prompt_tokens"] = chunk.usage.prompt_tokens
                    usage_dict["completion_tokens"] = chunk.usage.completion_tokens
                    usage_dict["total_tokens"] = chunk.usage.total_tokens

                if chunk.finish_reason:
                    finish_reason = chunk.finish_reason
        except asyncio.CancelledError as error:
            primary_error = error
            self._last_partial = LLMResponse(
                content=content,
                tool_calls=list(tool_calls),
                finish_reason="cancelled",
                reasoning_content=reasoning_content or None,
                usage=Usage(
                    prompt_tokens=usage_dict["prompt_tokens"],
                    completion_tokens=usage_dict["completion_tokens"],
                    total_tokens=usage_dict["total_tokens"],
                ),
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
            if failures:
                if primary_error is not None and all(primary_error is not item for item in failures):
                    failures.insert(0, primary_error)
                if len(failures) == 1:
                    raise failures[0]
                raise BaseExceptionGroup("LLM stream consumption and cleanup failed", failures) from None

        if ev.is_set():
            finish_reason = "cancelled"

        if not ev.is_set() and usage_dict["total_tokens"] == 0:
            logger.warning(
                "LLM provider did not return token usage for streaming response.",
            )
            # NOTE: 借用404代指无效的total_tokens
            usage_dict["total_tokens"] = 404

        # 计算计时数据
        reasoning_duration_ms = 0
        if reasoning_start_ts is not None and reasoning_end_ts is not None:
            reasoning_duration_ms = int((reasoning_end_ts - reasoning_start_ts) * 1000)

        content_duration_ms = 0
        if content_start_ts is not None and content_end_ts is not None:
            content_duration_ms = int((content_end_ts - content_start_ts) * 1000)

        total_duration_ms = reasoning_duration_ms + content_duration_ms
        completion_tokens = usage_dict["completion_tokens"]
        tokens_per_second = 0.0
        if total_duration_ms > 0 and completion_tokens > 0:
            tokens_per_second = round(completion_tokens / (total_duration_ms / 1000), 2)

        metrics = MessageMetrics(
            reasoning_duration_ms=reasoning_duration_ms,
            content_duration_ms=content_duration_ms,
            completion_tokens=completion_tokens,
            tokens_per_second=tokens_per_second,
        )

        response = LLMResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            reasoning_content=reasoning_content or None,
            usage=Usage(
                prompt_tokens=usage_dict["prompt_tokens"],
                completion_tokens=usage_dict["completion_tokens"],
                total_tokens=usage_dict["total_tokens"],
            ),
            metrics=metrics,
        )
        # 保存本轮快照供取消路径取回（只包含完整 tool_call）。
        self._last_partial = response
        return response

    def partial_result(self, *, finish_reason: str = "cancelled") -> LLMResponse | None:
        """返回当前已显示内容的快照（完整 tool_calls 之前的部分）。

        用于强制中断时保留用户已看到的部分文字；不伪造未完成的工具调用。
        无已收到内容时返回 None。
        """
        snapshot = self._last_partial
        if snapshot is None:
            return None
        return snapshot.model_copy(update={"finish_reason": finish_reason})
