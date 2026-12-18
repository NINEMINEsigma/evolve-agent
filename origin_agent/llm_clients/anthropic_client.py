"""Anthropic 兼容的 LLM 客户端。

提供两个接口：
  - ``chat()`` — 非流式请求，返回完整 :class:`LLMResponse`
  - ``chat_stream()`` — 流式请求，逐块 yield :class:`StreamChunk`

使用 ``anthropic`` SDK。配置来自 RuntimeContext
（api_key、base_url、model、temperature、max_output_tokens），
密钥通过环境变量兜底（``ANTHROPIC_API_KEY``）。

支持 thinking（reasoning）内容的解析与续传。图片会转换为 Anthropic image block；
音频和视频无法忠实表达时，wire format 转换阶段抛出 ``UnsupportedModalityError``，
不会静默替换为文本占位符。
``response_format`` 在本实现中忽略。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncGenerator, Callable, Iterator, Sequence
from contextlib import aclosing
from copy import deepcopy
from itertools import count
from typing import Any, Optional

import anthropic
import dirtyjson
import httpcore
import httpx
from anthropic.types import Message, MessageDeltaUsage, Usage as AnthropicUsage

from abstract.llm.client import BaseLLMClient
from abstract.llm.history_context import HistoryContext, MediaWireObserver
from entity.error import LLMAPIStatusError, LLMStreamInterrupted
from entity.history_type import History, ReasoningPart, ReplyBodyPart, ReplyPart, ReplyToolCallPart, TextBlock, index_tool_pairs
from entity.puretype import JSONObject, LLMProfile, ToolCallDelta, ToolCallDeltaPhase, ToolCallRequest, Usage
from entity.puretype_after import LLMResponse, PreparedMultimodalRequest, StreamChunk
from llm_clients.message_view import request_template_reader
from llm_clients.anthropic_codec import decode_block, encode_blocks
from llm_clients.api_errors import api_status_error
from llm_clients.formats import messages_to_anthropic_list
from system.templates import read_template
from util.assistant_content import reply_body_text, reply_reasoning_text, source_identity
from entity.constant import (
    BACKOFF_BASE,
    LLM_DEFAULT_REASONING_EFFORT,
    LLM_RETRY_COUNT,
    TOOL_RESULT_PREVIEW_CHARS,
)

logger = logging.getLogger(__name__)


_ANTHROPIC_EFFORT_VALUES = frozenset({"low", "medium", "high", "xhigh", "max"})
_ANTHROPIC_EFFORT_ALIASES = {"minimal": "low"}


def _normalize_reasoning_effort(value: str) -> str | None:
    """Normalize the shared Profile reasoning value for Anthropic Messages."""
    normalized = (value or LLM_DEFAULT_REASONING_EFFORT).strip().lower()
    if normalized in ("", "none"):
        return None
    normalized = _ANTHROPIC_EFFORT_ALIASES.get(normalized, normalized)
    if normalized not in _ANTHROPIC_EFFORT_VALUES:
        supported = ", ".join(sorted(_ANTHROPIC_EFFORT_VALUES))
        raise ValueError(
            f"Unsupported Anthropic reasoning effort {value!r}; "
            f"expected none, minimal, or one of: {supported}"
        )
    return normalized


# ---------------------------------------------------------------------------
# 客户端
# ---------------------------------------------------------------------------


class AnthropicLLMClient(BaseLLMClient):
    """Anthropic SDK 的薄封装。

    接收 ``api_key``、``base_url``、``model``、``temperature``、
    ``max_output_tokens`` 等具体参数。
    ``api_key`` 兜底到 ``ANTHROPIC_API_KEY`` 环境变量。

    如需从 ``RuntimeContext`` 构造，使用 :meth:`from_context`。
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        temperature: float,
        max_output_tokens: int,
        reasoning_effort: str = LLM_DEFAULT_REASONING_EFFORT,
        *,
        default_headers: dict[str, str] | None = None,
        client_kwargs: JSONObject | None = None,
        profile_name: str = "",
    ) -> None:
        if not api_key:
            logger.warning(
                "No Anthropic API key configured — set ANTHROPIC_API_KEY env var "
                "or pass it via constructor"
            )

        # SDK边界接受动态关键字，保持JSON值不变，不预判名称或重名。
        sdk_kwargs: dict[str, Any] = deepcopy(client_kwargs) if client_kwargs is not None else {}
        self._client: anthropic.AsyncAnthropic = anthropic.AsyncAnthropic(
            api_key=api_key,
            base_url=base_url,
            default_headers=deepcopy(default_headers) if default_headers is not None else {},
            **sdk_kwargs,
        )
        self._model: str = model
        self._source = source_identity("anthropic", str(self._client.base_url), model, profile_name)
        self._temperature: float = temperature
        self._max_tokens: int = max_output_tokens
        self._reasoning_effort: str = reasoning_effort or LLM_DEFAULT_REASONING_EFFORT

    @property
    def _history_reply_source(self) -> str:
        return self._source

    # -- 内部构造请求参数 --------------------------------------------------

    def _build_kwargs(
        self,
        messages: list[dict[str, Any]],
        system: str,
        tools: Optional[list[dict[str, Any]]] = None,
        stream: bool = False,
        *,
        require_tool_call: bool = False,
    ) -> dict[str, Any]:
        """构造 Anthropic Messages API 的请求参数。"""
        effort = _normalize_reasoning_effort(self._reasoning_effort)
        kwargs: dict[str, Any] = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "messages": messages,
            "stream": stream,
        }
        if effort is None:
            kwargs["temperature"] = self._temperature
            kwargs["thinking"] = {"type": "disabled"}
        else:
            # Adaptive thinking controls the reasoning budget through effort.
            # Anthropic extended thinking does not accept a custom temperature.
            kwargs["thinking"] = {"type": "adaptive"}
            kwargs["output_config"] = {"effort": effort}
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools
        if require_tool_call:
            kwargs["tool_choice"] = {"type": "any"}
        return kwargs

    # -- 公开 API ----------------------------------------------------------

    async def aclose(self) -> None:
        """Close the SDK connection pool after active operations finish."""
        await self._client.close()

    async def chat(
        self,
        history: History,
        tools: Optional[list[dict[str, Any]]] = None,
        response_format: Optional[dict[str, str]] = None,
        character: str = "",
        *,
        context: HistoryContext | None = None,
        require_tool_call: bool = False,
    ) -> LLMResponse:
        """Fall back to streaming when the SDK requires it for this request."""
        view, occupied = await self._prepare_request(history, character, context)
        reader = context.request_template_reader() if context is not None else request_template_reader(read_template)
        kwargs = await self.build_request_body(view, context, lambda candidate, observe: self._encode_request(
            candidate, character=character, tools=tools, stream=False, require_tool_call=require_tool_call,
            observe_media=observe, template_reader=reader,
        ))
        try:
            return await self._chat_non_stream(kwargs, occupied, context)
        except Exception as exc:
            if not _is_streaming_required_error(exc):
                raise
            logger.info("Anthropic requires streaming for this request; preparing its streaming body")
        return await _collect_stream_to_response(self._stream_request(
            view, occupied, character=character, context=context, tools=tools, require_tool_call=require_tool_call,
        ))

    async def _prepare_request(
        self, history: History, character: str, context: HistoryContext | None,
    ) -> tuple[PreparedMultimodalRequest, frozenset[str]]:
        occupied = frozenset(index_tool_pairs(tuple(history.iter_messages())))
        return await self.prepare_context(history, character, context), occupied

    def _encode_request(
        self, view: PreparedMultimodalRequest, *, character: str, tools: list[dict[str, Any]] | None,
        stream: bool, require_tool_call: bool, template_reader: Callable[[str], str],
        observe_media: MediaWireObserver | None = None, retained: Sequence[ReplyPart] = (),
    ) -> dict[str, Any]:
        messages, system = messages_to_anthropic_list(
            view.messages, character, last_user_message=view.last_user_message, source=self._source,
            template_reader=template_reader, observe_media=observe_media,
        )
        if retained:
            messages = _build_resume_messages(messages, retained, template_reader=template_reader)
        anthropic_tools = _openai_tools_to_anthropic(tools) if tools else None
        return self._build_kwargs(messages, system, anthropic_tools, stream=stream, require_tool_call=require_tool_call)

    def _encode_initial_stream_request(
        self, view: PreparedMultimodalRequest, *, character: str, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, require_tool_call: bool,
        observe_media: MediaWireObserver | None, template_reader: Callable[[str], str],
    ) -> dict[str, Any]:
        return self._encode_request(
            view, character=character, tools=tools, stream=True, require_tool_call=require_tool_call,
            template_reader=template_reader, observe_media=observe_media,
        )

    async def _chat_non_stream(
        self, kwargs: dict[str, Any], occupied: frozenset[str], context: HistoryContext | None,
    ) -> LLMResponse:
        for attempt in range(LLM_RETRY_COUNT):
            if context is not None:
                context.require_request_ready()
            try:
                response: Any = await self._client.messages.create(**kwargs)
                return _parse_message(response, self._source, occupied)
            except (
                anthropic.APIConnectionError,
                anthropic.APITimeoutError,
                anthropic.RateLimitError,
                anthropic.InternalServerError,
            ) as exc:
                if attempt < LLM_RETRY_COUNT - 1:
                    wait: float = BACKOFF_BASE * (2 ** attempt)
                    logger.warning(
                        "Anthropic transient error (attempt %d/%d): %s. Retrying in %.1fs...",
                        attempt + 1,
                        LLM_RETRY_COUNT,
                        exc,
                        wait,
                    )
                    await asyncio.sleep(wait)
                else:
                    logger.error(
                        "Anthropic transient error exhausted all %d retries: %s",
                        LLM_RETRY_COUNT,
                        exc,
                    )
                    raise
            except anthropic.APIStatusError as exc:
                raise _convert_status_error(exc) from exc

        # 所有代码路径都已 return 或 raise，此处不可达（保留以安抚类型检查器）
        raise AssertionError("unreachable")

    async def chat_stream(
        self,
        history: History,
        tools: Optional[list[dict[str, Any]]] = None,
        response_format: Optional[dict[str, str]] = None,
        character: str = "",
        *,
        context: HistoryContext | None = None,
        require_tool_call: bool = False,
    ) -> AsyncGenerator[StreamChunk, None]:
        if context is not None:
            await self.prepare_stream_request(history, character, context, tools=tools, require_tool_call=require_tool_call)
        view, occupied = await self._prepare_request(history, character, context)
        async with aclosing(self._stream_request(
            view, occupied, character=character, context=context, tools=tools, require_tool_call=require_tool_call,
        )) as stream:
            async for chunk in stream:
                yield chunk

    async def _stream_request(
        self, view: PreparedMultimodalRequest, occupied: frozenset[str], *, character: str,
        context: HistoryContext | None, tools: list[dict[str, Any]] | None, require_tool_call: bool,
    ) -> AsyncGenerator[StreamChunk, None]:
        reader = context.request_template_reader() if context is not None else request_template_reader(read_template)
        initial = (context.find_initial_stream_body(self, tools=tools, response_format=None,
                                                   require_tool_call=require_tool_call) if context is not None else None)
        if initial is None:
            initial = await self.build_request_body(view, context, lambda candidate, observe: self._encode_initial_stream_request(
                candidate, character=character, tools=tools, response_format=None, require_tool_call=require_tool_call,
                observe_media=observe, template_reader=reader,
            ))
            if context is not None:
                context.remember_initial_stream_body(self, initial, tools=tools, response_format=None,
                                                     require_tool_call=require_tool_call)
        kwargs = initial
        retained: list[ReplyPart] = []
        resume_length = 0
        used_call_ids = set(occupied)
        next_index = count()

        for attempt in range(LLM_RETRY_COUNT):
            if len(retained) != resume_length:
                kwargs = await self.build_request_body(view, context, lambda candidate, observe: self._encode_request(
                    candidate, character=character, tools=tools, stream=True, require_tool_call=require_tool_call,
                    template_reader=reader, observe_media=observe, retained=retained,
                ))
                resume_length = len(retained)
            if context is not None:
                context.require_request_ready()
            state = _StreamAttempt()
            try:
                stream = await self._client.messages.create(**kwargs)
                async with stream, aclosing(_consume_one_stream(stream, state, used_call_ids, next_index)) as chunks:
                    async for chunk in chunks:
                        yield chunk
            except Exception as exc:
                if (
                    state.finish_reason is None
                    and (isinstance(exc, (LLMStreamInterrupted, anthropic.RateLimitError)) or _is_retriable_stream_error(exc))
                ):
                    if any(isinstance(state.parts[index], ReasoningPart) for index in state.open_blocks):
                        raise RuntimeError("Anthropic stream interrupted before a thinking block completed") from exc
                    if attempt < LLM_RETRY_COUNT - 1:
                        retained.extend(state.retained_parts())
                        discarded = tuple(state.tool_indices[index] for index in sorted(state.open_blocks)
                                          if index in state.tool_indices)
                        if discarded:
                            yield StreamChunk(discarded_tool_call_indices=discarded)
                        wait = BACKOFF_BASE * (2 ** attempt)
                        logger.warning(
                            "Anthropic stream interrupted (attempt %d/%d): %s. Retrying in %.1fs...",
                            attempt + 1, LLM_RETRY_COUNT, type(exc).__name__, wait,
                        )
                        await asyncio.sleep(wait)
                        continue
                if isinstance(exc, anthropic.APIStatusError):
                    raise _convert_status_error(exc) from exc
                raise

            retained.extend(state.retained_parts())
            assert state.finish_reason is not None
            final = _build_response(retained, self._source, state.finish_reason, state.usage)
            yield StreamChunk(completed_response=final, finish_reason=final.finish_reason, usage=state.usage)
            return
        raise AssertionError("unreachable")


class _StreamAttempt:
    def __init__(self) -> None:
        self.parts: dict[int, ReplyPart] = {}
        self.open_blocks: set[int] = set()
        self.tool_indices: dict[int, int] = {}
        self.tool_args: dict[int, list[str]] = {}
        self.finish_reason: str | None = None
        self.usage: Usage | None = None

    def retained_parts(self) -> Iterator[ReplyPart]:
        for index, part in sorted(self.parts.items()):
            if index not in self.open_blocks or (isinstance(part, ReplyBodyPart) and reply_body_text((part,))):
                yield part


async def _consume_one_stream(
    stream: Any, state: _StreamAttempt, used_call_ids: set[str], next_index: Iterator[int],
) -> AsyncGenerator[StreamChunk, None]:
    finish_reason = None
    async for event in stream:
        if event.type == "message_start":
            if event.message.usage is not None:
                state.usage = _extract_usage(event.message.usage)
        elif event.type == "content_block_start":
            index = event.index
            if type(index) is not int or index < 0 or index in state.parts:
                raise ValueError(f"Invalid or duplicate Anthropic content index {index}")
            raw = event.content_block.model_dump(mode="json", exclude_unset=True)
            part = decode_block(raw)
            state.parts[index] = part
            state.open_blocks.add(index)
            if isinstance(part, ReplyToolCallPart):
                _register_call_id(part, used_call_ids)
                tool_index = next(next_index)
                state.tool_indices[index] = tool_index
                state.tool_args[index] = []
                yield StreamChunk(tool_call_delta=ToolCallDelta(
                    id=part.id, name=part.name, index=tool_index, phase=ToolCallDeltaPhase.START,
                ))
            elif isinstance(part, ReplyBodyPart) and raw["text"]:
                yield StreamChunk(content_delta=raw["text"])
            elif isinstance(part, ReasoningPart) and part.text and part.text[0].text:
                yield StreamChunk(reasoning_delta=part.text[0].text)
        elif event.type == "content_block_delta":
            index, delta = event.index, event.delta
            if index not in state.open_blocks:
                raise ValueError(f"Anthropic delta outside open block {index}")
            part = state.parts[index]
            if isinstance(part, ReplyBodyPart):
                if delta.type == "text_delta":
                    block = part.blocks[0]
                    assert isinstance(block, TextBlock)
                    block.text += delta.text
                    yield StreamChunk(content_delta=delta.text)
                    continue
                if delta.type == "citations_delta":
                    continue
            elif isinstance(part, ReasoningPart) and part.encrypted is None:
                if delta.type == "thinking_delta":
                    part.text[0].text += delta.thinking
                    yield StreamChunk(reasoning_delta=delta.thinking)
                    continue
                if delta.type == "signature_delta":
                    part.signature = (part.signature or "") + delta.signature
                    continue
            elif isinstance(part, ReplyToolCallPart) and delta.type in ("input_json_delta", "tool_use_delta"):
                state.tool_args[index].append(delta.partial_json)
                yield StreamChunk(tool_call_delta=ToolCallDelta(
                    id=part.id, index=state.tool_indices[index], args_delta=delta.partial_json,
                    phase=ToolCallDeltaPhase.APPEND,
                ))
                continue
            raise ValueError(f"Unsupported Anthropic content delta {delta.type!r} at index {index}")
        elif event.type == "content_block_stop":
            index = event.index
            state.open_blocks.remove(index)
            part = state.parts[index]
            _validate_completed_part(part)
            if isinstance(part, ReplyToolCallPart):
                pieces = state.tool_args.pop(index)
                if pieces:
                    state.parts[index] = ReplyToolCallPart(
                        id=part.id, name=part.name, arguments=_safe_json_parse("".join(pieces)),
                    )
                yield StreamChunk(tool_call_delta=ToolCallDelta(
                    id=part.id, index=state.tool_indices[index], phase=ToolCallDeltaPhase.DONE,
                ))
        elif event.type == "message_delta":
            if event.delta.stop_reason:
                finish_reason = _map_stop_reason(event.delta.stop_reason)
            if event.usage is not None:
                usage = _extract_usage(event.usage)
                prompt = usage.prompt_tokens or (state.usage.prompt_tokens if state.usage is not None else 0)
                state.usage = Usage(prompt_tokens=prompt, completion_tokens=usage.completion_tokens,
                                    total_tokens=prompt + usage.completion_tokens)
        elif event.type == "message_stop":
            if not finish_reason or state.open_blocks:
                raise RuntimeError("Anthropic stream ended before all blocks and the message completed")
            state.finish_reason = finish_reason
            return
    raise LLMStreamInterrupted("Anthropic stream ended before message_stop")


# ---------------------------------------------------------------------------
# 续传 / 重试辅助
# ---------------------------------------------------------------------------


def _is_retriable_stream_error(exc: Exception) -> bool:
    """判断异常是否为流式传输过程中可恢复的网络错误。"""
    retriable_types: tuple[type[Exception], ...] = (
        anthropic.APIConnectionError,
        anthropic.APITimeoutError,
        anthropic.InternalServerError,
    )
    if isinstance(exc, retriable_types):
        return True
    if isinstance(exc, (httpx.ReadError, httpx.ConnectError, httpx.TimeoutException)):
        return True
    if isinstance(exc, (httpcore.ReadError, httpcore.ConnectError, httpcore.ConnectTimeout)):
        return True
    return False


def _is_streaming_required_error(exc: Exception) -> bool:
    """检测异常是否为 Anthropic API 要求使用流式请求（10 分钟限制）。"""
    return "streaming is required" in str(exc).lower()


def _convert_status_error(exc: anthropic.APIStatusError) -> LLMAPIStatusError:
    return api_status_error(
        exc, status_code=exc.status_code, body=exc.body,
        request_id=exc.response.headers.get("request-id"),
    )


def _build_resume_messages(
    original_messages: list[dict[str, Any]],
    parts: Sequence[ReplyPart],
    *, template_reader: Callable[[str], str],
) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    has_calls = False
    for block in encode_blocks(parts):
        if block["type"] == "tool_use":
            # Native tool_use requires an immediate tool_result. No local tool has run yet.
            has_calls = True
            description = json.dumps(block, ensure_ascii=False, allow_nan=False)
            blocks.append({"type": "text", "text": f"Tool call already emitted (not executed): {description}"})
        elif block["type"] != "text" or block["text"]:
            blocks.append(block)
    if not blocks:
        return original_messages

    prompt = template_reader("llm/stream_resume.txt")
    if has_calls:
        prompt += "\nThe listed tool calls are pending local execution. Do not emit them again."
    return [
        *original_messages,
        {"role": "assistant", "content": blocks},
        {"role": "user", "content": [{"type": "text", "text": prompt}]},
    ]


# ---------------------------------------------------------------------------
# 工具 schema 转换
# ---------------------------------------------------------------------------


def _openai_tools_to_anthropic(
    tools: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """将 OpenAI 格式工具 schema 转换为 Anthropic 格式。"""
    anthropic_tools: list[dict[str, Any]] = []
    for tool in tools:
        if tool.get("type") != "function":
            continue
        function = tool.get("function", {}) or {}
        name = function.get("name", "")
        if not name:
            continue
        anthropic_tools.append({
            "name": name,
            "description": function.get("description", ""),
            "input_schema": _ensure_input_schema(function.get("parameters", {})),
        })
    return anthropic_tools


def _ensure_input_schema(parameters: Any) -> dict[str, Any]:
    """确保 Anthropic input_schema 顶层为 JSON Schema object。"""
    if not isinstance(parameters, dict):
        return {"type": "object"}
    schema = dict(parameters)
    if schema.get("type") is None:
        schema["type"] = "object"
    return schema


# ---------------------------------------------------------------------------
# 响应解析
# ---------------------------------------------------------------------------


async def _collect_stream_to_response(stream: AsyncGenerator[StreamChunk, None]) -> LLMResponse:
    """Collect the authoritative terminal response without rebuilding it from display deltas."""
    final: LLMResponse | None = None
    async with aclosing(stream):
        async for chunk in stream:
            if chunk.completed_response is not None:
                final = chunk.completed_response
    if final is None:
        raise RuntimeError("Anthropic stream ended without a final response")
    return final


def _register_call_id(part: ReplyToolCallPart, used_ids: set[str]) -> None:
    if part.id in used_ids:
        raise ValueError(f"Conflicting Anthropic tool call ID {part.id!r}")
    used_ids.add(part.id)


def _validate_completed_part(part: ReplyPart) -> None:
    if isinstance(part, ReasoningPart) and part.encrypted is None and not part.signature:
        raise ValueError("Anthropic thinking block is missing its signature")


def _parse_message(response: Message, source: str, occupied: frozenset[str]) -> LLMResponse:
    parts: list[ReplyPart] = []
    used_ids = set(occupied)
    for block in response.content:
        part = decode_block(block.model_dump(mode="json", exclude_unset=True))
        _validate_completed_part(part)
        if isinstance(part, ReplyToolCallPart):
            _register_call_id(part, used_ids)
        parts.append(part)
    return _build_response(parts, source, _map_stop_reason(response.stop_reason), _extract_usage(response.usage))


def _build_response(parts: list[ReplyPart], source: str, finish_reason: str, usage: Usage | None) -> LLMResponse:
    tool_calls: list[ToolCallRequest] = []
    for part in parts:
        if isinstance(part, ReplyToolCallPart):
            if isinstance(part.arguments, str):
                raise ValueError(f"Anthropic requires object arguments for tool call {part.id!r}")
            tool_calls.append(ToolCallRequest(id=part.id, name=part.name, arguments=part.arguments))
    return LLMResponse(
        content=reply_body_text(parts), reasoning_content=reply_reasoning_text(parts),
        reply_parts=parts, source=source, tool_calls=tool_calls, finish_reason=finish_reason,
        usage=usage if usage is not None else Usage(),
    )


def _map_stop_reason(stop_reason: Any) -> str:
    """将 Anthropic stop_reason 映射为 OpenAI 兼容的 finish_reason。"""
    if stop_reason == "end_turn":
        return "stop"
    if stop_reason == "tool_use":
        return "tool_calls"
    if stop_reason == "max_tokens":
        return "length"
    return stop_reason or "stop"


def _extract_usage(usage: AnthropicUsage | MessageDeltaUsage | None) -> Usage:
    """Count uncached and cached input tokens in the prompt total."""
    if usage is None:
        return Usage()
    full_prompt = (usage.input_tokens or 0) + (usage.cache_read_input_tokens or 0) + (usage.cache_creation_input_tokens or 0)
    return Usage(
        prompt_tokens=full_prompt,
        completion_tokens=usage.output_tokens,
        total_tokens=full_prompt + usage.output_tokens,
    )


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------


def _safe_json_parse(raw: str) -> dict[str, Any]:
    """安全解析 JSON 字符串，失败时返回带错误信息的 dict。"""
    if isinstance(raw, str) and raw.strip() == "":
        return {}

    try:
        result = dirtyjson.loads(raw)
        if isinstance(result, dict):
            return result
    except Exception as exc:
        logger.warning(
            "Failed to parse Anthropic tool use input (%d chars): %s: %s",
            len(raw),
            type(exc).__name__,
            exc,
        )
        return {
            "_parse_error": True,
            "_parse_error_type": type(exc).__name__,
            "_parse_error_msg": str(exc),
            "_raw_preview": raw[:TOOL_RESULT_PREVIEW_CHARS],
        }

    logger.warning(
        "Failed to parse Anthropic tool use input (%d chars): %s ...",
        len(raw),
        raw[:300],
    )
    return {
        "_parse_error": True,
        "_raw_preview": raw[:TOOL_RESULT_PREVIEW_CHARS],
    }


# ---------------------------------------------------------------------------
# 模块工厂
# ---------------------------------------------------------------------------


def create_llm_client(profile: LLMProfile) -> AnthropicLLMClient:
    """按 profile 构造 Anthropic LLM 客户端。
    """
    return AnthropicLLMClient(
        api_key=profile.api_key
        or os.environ.get("ANTHROPIC_API_KEY", ""),
        base_url=profile.base_url,
        model=profile.model,
        temperature=profile.temperature,
        max_output_tokens=profile.max_output_tokens,
        reasoning_effort=profile.reasoning_effort,
        default_headers=profile.default_headers,
        client_kwargs=profile.client_kwargs,
        profile_name=profile.name,
    )
