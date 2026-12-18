"""OpenAI-compatible Chat Completions client for current History replies."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterable, AsyncIterator, Callable, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, cast

import httpcore
import httpx
import openai
from openai.types.chat import ChatCompletion, ChatCompletionChunk, ChatCompletionMessage

from abstract.llm.client import BaseLLMClient
from abstract.llm.history_context import HistoryContext, MediaWireObserver
from entity.constant import BACKOFF_BASE, LLM_DEFAULT_REASONING_EFFORT, LLM_RETRY_COUNT
from entity.error import LLMAPIStatusError, LLMStreamInterrupted
from entity.history_type import History, ReasoningPart, ReplyPart, index_tool_pairs
from entity.puretype import JSONObject, LLMProfile, ToolCallDelta, ToolCallDeltaPhase, ToolCallRequest, Usage
from entity.puretype_after import LLMResponse, PreparedMultimodalRequest, StreamChunk
from llm_clients.message_view import request_template_reader
from llm_clients.api_errors import api_status_error
from llm_clients.chat_reasoning import chat_reply_parts, merge_detail_deltas
from llm_clients.formats import messages_to_openai_list
from system.templates import read_template
from util.assistant_content import reply_body_text, reply_reasoning_text, source_identity
from util.json_value import validate_json_value

logger = logging.getLogger(__name__)


@dataclass
class _ToolBuffer:
    index: int
    id: str = ""
    name: str = ""
    arguments: str = ""
    argument_fragment_count: int = 0

    def delta(self, phase: ToolCallDeltaPhase, args_delta: str = "") -> ToolCallDelta:
        return ToolCallDelta(id=self.id, index=self.index, name=self.name, phase=phase, args_delta=args_delta)


@dataclass
class _ChatAttempt:
    text: str = ""
    refusal: str = ""
    reasoning: str = ""
    reasoning_deltas: str = ""
    details: dict[tuple[str, int | str], dict[str, Any]] = field(default_factory=dict)
    calls: dict[int, _ToolBuffer] = field(default_factory=dict)
    finish_reason: str | None = None
    usage: Usage | None = None

    def reply_parts(self, calls: Sequence[ToolCallRequest]) -> list[ReplyPart]:
        return chat_reply_parts(
            self.text, self.refusal, self.reasoning or self.reasoning_deltas,
            list(self.details.values()), calls,
        )

    def completed_calls(
        self, local_names: set[str] | None, *, interrupted: bool,
    ) -> tuple[list[tuple[_ToolBuffer, ToolCallRequest]], tuple[int, ...]]:
        completed: list[tuple[_ToolBuffer, ToolCallRequest]] = []
        discarded: list[int] = []
        for _, buffer in sorted(self.calls.items()):
            try:
                if not buffer.id or not buffer.name.strip():
                    raise ValueError("Missing Chat Completions function call ID or name")
                arguments = _parse_arguments(buffer.arguments)
            except ValueError as exc:
                if not interrupted:
                    if isinstance(exc, json.JSONDecodeError):
                        tool_name = (
                            buffer.name if local_names is not None and buffer.name in local_names else "<undeclared>"
                        )
                        finish_reason = self.finish_reason
                        if finish_reason not in (None, "stop", "length", "tool_calls", "content_filter", "function_call"):
                            finish_reason = "<unrecognized>"
                        exc.add_note(
                            f"Tool argument JSON: index={buffer.index} tool_name={tool_name!r} "
                            f"finish_reason={finish_reason!r} argument_chars={len(buffer.arguments)} "
                            f"argument_fragments={buffer.argument_fragment_count} json_offset={exc.pos}"
                        )
                    raise ValueError(f"Incomplete Chat Completions function call at index {buffer.index}") from exc
                discarded.append(buffer.index)
                continue
            completed.append((buffer, _tool_request(buffer.id, buffer.name, arguments, local_names)))
        return completed, tuple(discarded)


class OpenAILLMClient(BaseLLMClient):
    """Own the SDK connection pool for a Chat Completions Profile."""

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
                "No LLM API key configured — set OPENAI_API_KEY env var "
                "or pass it via constructor"
            )

        # SDK 边界接受动态关键字，保持 JSON 值不变，不预判名称或重名。
        sdk_kwargs: dict[str, Any] = deepcopy(client_kwargs) if client_kwargs is not None else {}
        self._client = openai.AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            default_headers=deepcopy(default_headers) if default_headers is not None else {},
            **sdk_kwargs,
        )
        self._model = model
        self._source = source_identity("chat", str(self._client.base_url), model, profile_name)
        self._temperature = temperature
        self._max_tokens = max_output_tokens
        self._reasoning_effort = reasoning_effort or LLM_DEFAULT_REASONING_EFFORT

    async def aclose(self) -> None:
        """Close the SDK connection pool after active operations finish."""
        await self._client.close()

    def _build_kwargs(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        stream: bool = False,
        response_format: dict[str, str] | None = None,
        *,
        require_tool_call: bool = False,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": self._temperature,
            "max_completion_tokens": self._max_tokens,
            "stream": stream,
        }
        if stream:
            kwargs["stream_options"] = {"include_usage": True}
        if tools:
            kwargs["tools"] = tools
        if require_tool_call:
            kwargs["tool_choice"] = "required"
        kwargs["reasoning_effort"] = self._reasoning_effort
        if response_format:
            kwargs["response_format"] = response_format
        return kwargs

    async def _prepare_request(
        self, history: History, character: str, context: HistoryContext | None,
    ) -> tuple[PreparedMultimodalRequest, set[str]]:
        occupied_ids = set(index_tool_pairs(tuple(history.iter_messages())))
        return await self.prepare_context(history, character, context), occupied_ids

    def _encode_request(
        self, view: PreparedMultimodalRequest, *, character: str, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, stream: bool, require_tool_call: bool,
        template_reader: Callable[[str], str], observe_media: MediaWireObserver | None = None,
        resume_parts: Sequence[ReplyPart] = (), resume_calls: Sequence[ToolCallRequest] = (),
    ) -> dict[str, Any]:
        messages = messages_to_openai_list(
            view.messages, current_character_agent=character, last_user_message=view.last_user_message,
            source=self._source, template_reader=template_reader, observe_media=observe_media,
        )
        if resume_parts:
            messages = _build_resume_messages(messages, resume_parts, resume_calls, template_reader=template_reader)
        return self._build_kwargs(messages, tools, stream, response_format, require_tool_call=require_tool_call)

    def _encode_initial_stream_request(
        self, view: PreparedMultimodalRequest, *, character: str, tools: list[dict[str, Any]] | None,
        response_format: dict[str, str] | None, require_tool_call: bool,
        observe_media: MediaWireObserver | None, template_reader: Callable[[str], str],
    ) -> dict[str, Any]:
        return self._encode_request(
            view, character=character, tools=tools, response_format=response_format, stream=True,
            require_tool_call=require_tool_call, observe_media=observe_media, template_reader=template_reader,
        )

    async def chat(
        self,
        history: History,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, str] | None = None,
        character: str = "",
        *,
        context: HistoryContext | None = None,
        require_tool_call: bool = False,
    ) -> LLMResponse:
        view, occupied_ids = await self._prepare_request(history, character, context)
        local_names = _local_tool_names(tools)
        reader = context.request_template_reader() if context is not None else request_template_reader(read_template)
        kwargs = await self.build_request_body(view, context, lambda candidate, observe: self._encode_request(
            candidate, character=character, tools=tools, stream=False, response_format=response_format,
            require_tool_call=require_tool_call, template_reader=reader, observe_media=observe,
        ))

        for attempt in range(LLM_RETRY_COUNT):
            if context is not None:
                context.require_request_ready()
            try:
                completion = cast(ChatCompletion, await self._client.chat.completions.create(**kwargs))
                break
            except (openai.APIConnectionError, openai.APITimeoutError, openai.RateLimitError, openai.InternalServerError) as exc:
                if attempt == LLM_RETRY_COUNT - 1:
                    raise
                await _retry_wait(attempt, exc)
            except openai.APIStatusError as exc:
                raise _convert_status_error(exc) from exc
        else:
            raise AssertionError("unreachable")

        if not completion.choices:
            raise RuntimeError("LLM returned empty choices list")
        choice = completion.choices[0]
        message = choice.message
        extra = message.model_extra or {}
        calls = _extract_tool_calls(message, occupied_ids, local_names)
        details = extra.get("reasoning_details") or []
        parts = chat_reply_parts(message.content or "", message.refusal or "", _plain_reasoning(extra), details, calls)
        usage = completion.usage
        return _completed_response(
            parts, calls, choice.finish_reason or "stop",
            Usage(prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens,
                  total_tokens=usage.total_tokens) if usage is not None else None,
            source=self._source if details else None,
        )

    async def chat_stream(
        self,
        history: History,
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, str] | None = None,
        character: str = "",
        *,
        context: HistoryContext | None = None,
        require_tool_call: bool = False,
    ) -> AsyncIterator[StreamChunk]:
        view, occupied_ids = await self._prepare_request(history, character, context)
        local_names = _local_tool_names(tools)
        call_ids = set(occupied_ids)
        next_tool_index = 0
        parts: list[ReplyPart] = []
        calls: list[ToolCallRequest] = []
        reader = context.request_template_reader() if context is not None else request_template_reader(read_template)
        if context is not None:
            await self.prepare_stream_request(history, character, context, tools=tools, response_format=response_format,
                                              require_tool_call=require_tool_call)
            initial = context.find_initial_stream_body(self, tools=tools, response_format=response_format,
                                                       require_tool_call=require_tool_call)
            if initial is None:
                raise RuntimeError("Initial Chat Completions stream body is missing")
        else:
            initial = await self.build_request_body(view, None, lambda candidate, observe: self._encode_initial_stream_request(
                candidate, character=character, tools=tools, response_format=response_format,
                require_tool_call=require_tool_call, observe_media=observe, template_reader=reader,
            ))
        kwargs = initial
        resume_size = (0, 0)

        for attempt in range(LLM_RETRY_COUNT):
            state = _ChatAttempt()
            if parts and resume_size != (len(parts), len(calls)):
                kwargs = await self.build_request_body(view, context, lambda candidate, observe: self._encode_request(
                    candidate, character=character, tools=tools, response_format=response_format, stream=True,
                    require_tool_call=require_tool_call, template_reader=reader, observe_media=observe,
                    resume_parts=parts, resume_calls=calls,
                ))
                resume_size = (len(parts), len(calls))
            if context is not None:
                context.require_request_ready()
            retry_error: Exception | None = None
            try:
                stream = cast(openai.AsyncStream[ChatCompletionChunk], await self._client.chat.completions.create(**kwargs))
                async with stream:
                    async for chunk in _consume_one_stream(stream, state, call_ids, next_tool_index):
                        yield chunk
            except Exception as exc:
                retriable = _is_retriable_stream_error(exc)
                if not retriable or attempt == LLM_RETRY_COUNT - 1:
                    if isinstance(exc, openai.APIStatusError):
                        raise _convert_status_error(exc) from exc
                    if retriable and isinstance(exc, (httpx.HTTPError, httpcore.NetworkError, httpcore.TimeoutException)):
                        raise LLMStreamInterrupted("LLM stream interrupted") from exc
                    raise
                if state.details:
                    raise RuntimeError("Stream interrupted within a structured reasoning turn") from exc
                retry_error = exc

            # 每次 SDK 请求分配独立的逻辑索引；撤销不释放调用 ID。
            next_tool_index += len(state.calls)
            if retry_error is None and state.details and state.finish_reason is None:
                raise RuntimeError("Structured reasoning stream ended without a finish reason")
            completed, discarded = state.completed_calls(local_names, interrupted=retry_error is not None)
            attempt_calls = [call for _, call in completed]
            attempt_parts = state.reply_parts(attempt_calls)
            # 通用文本思考没有 reasoning_details 的来源；不能把它合成为续传细节。
            has_prior_reasoning = any(isinstance(part, ReasoningPart) for part in parts)
            source = self._source if state.details and not has_prior_reasoning else None
            parts.extend(attempt_parts)
            calls.extend(attempt_calls)
            if discarded:
                yield StreamChunk(discarded_tool_call_indices=discarded)
            for buffer, call in completed:
                yield StreamChunk(tool_call_delta=buffer.delta(ToolCallDeltaPhase.DONE), tool_call=call)

            if retry_error is not None:
                await _retry_wait(attempt, retry_error)
                continue

            finish = state.finish_reason or ("tool_calls" if calls else "stop")
            response = _completed_response(parts, calls, finish, state.usage, source=source)
            yield StreamChunk(completed_response=response, finish_reason=finish, usage=state.usage)
            return


async def _consume_one_stream(
    stream: AsyncIterable[ChatCompletionChunk], state: _ChatAttempt,
    used_call_ids: set[str], first_tool_index: int,
) -> AsyncIterator[StreamChunk]:
    async for chunk in stream:
        usage = chunk.usage
        if usage is not None and (state.usage is None or usage.total_tokens > 0):
            state.usage = Usage(
                prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens,
                total_tokens=usage.total_tokens,
            )
        if not chunk.choices:
            yield StreamChunk()
            continue
        choice = chunk.choices[0]
        if choice.finish_reason is not None:
            state.finish_reason = choice.finish_reason
        delta = choice.delta
        if delta is None:
            yield StreamChunk()
            continue

        state.text += delta.content or ""
        state.refusal += delta.refusal or ""
        extra = delta.model_extra or {}
        plain_reasoning = _plain_reasoning(extra)
        state.reasoning += plain_reasoning or ""
        details = extra.get("reasoning_details") or []
        merge_detail_deltas(state.details, details)
        reasoning_delta = plain_reasoning or "".join(part.get("text") or part.get("summary") or "" for part in details)
        state.reasoning_deltas += reasoning_delta
        content_delta = (delta.content or "") + (delta.refusal or "")
        yield StreamChunk(content_delta=content_delta or None, reasoning_delta=reasoning_delta or None)

        for tool in delta.tool_calls or ():
            sdk_index = tool.index
            if type(sdk_index) is not int or sdk_index < 0 or tool.type not in (None, "function"):
                raise ValueError("Invalid Chat Completions function call delta")
            buffer = state.calls.get(sdk_index)
            if buffer is None:
                buffer = _ToolBuffer(index=first_tool_index + len(state.calls))
                state.calls[sdk_index] = buffer
            had_id = bool(buffer.id)
            if tool.id:
                if (had_id and buffer.id != tool.id) or (not had_id and tool.id in used_call_ids):
                    raise ValueError(f"Conflicting Chat Completions function call ID at index {buffer.index}")
                buffer.id = tool.id
                used_call_ids.add(tool.id)
            name_delta = tool.function.name if tool.function is not None else None
            args_delta = tool.function.arguments if tool.function is not None else None
            buffer.name += name_delta or ""
            if args_delta:
                buffer.arguments += args_delta
                buffer.argument_fragment_count += 1
            if not buffer.id:
                if name_delta or args_delta:
                    yield StreamChunk(unbound_tool_delta=ToolCallDelta(
                        index=buffer.index, name=name_delta or "", args_delta=args_delta or "",
                        phase=ToolCallDeltaPhase.APPEND,
                    ))
                continue
            if not had_id:
                yield StreamChunk(tool_call_delta=buffer.delta(ToolCallDeltaPhase.START))
            if args_delta or (had_id and name_delta):
                yield StreamChunk(tool_call_delta=buffer.delta(ToolCallDeltaPhase.APPEND, args_delta or ""))


def _completed_response(
    parts: list[ReplyPart], calls: list[ToolCallRequest], finish_reason: str, usage: Usage | None,
    *, source: str | None,
) -> LLMResponse:
    return LLMResponse(
        content=reply_body_text(parts), reasoning_content=reply_reasoning_text(parts), tool_calls=calls,
        reply_parts=parts, source=source, finish_reason=finish_reason, usage=usage or Usage(),
    )


def _convert_status_error(exc: openai.APIStatusError) -> LLMAPIStatusError:
    return api_status_error(exc, status_code=exc.status_code, body=exc.body, request_id=exc.request_id)


def _is_retriable_stream_error(exc: Exception) -> bool:
    return isinstance(exc, (
        openai.APIConnectionError, openai.APITimeoutError, openai.RateLimitError, openai.InternalServerError,
        httpx.ReadError, httpx.ConnectError, httpx.TimeoutException,
        httpcore.ReadError, httpcore.ConnectError, httpcore.ConnectTimeout,
    ))


async def _retry_wait(attempt: int, error: Exception) -> None:
    wait = BACKOFF_BASE * (2 ** attempt)
    logger.warning(
        "LLM transient error (attempt %d/%d): %s. Retrying in %.1fs...",
        attempt + 1, LLM_RETRY_COUNT, type(error).__name__, wait,
    )
    await asyncio.sleep(wait)


def _build_resume_messages(
    original_messages: list[dict[str, Any]], parts: Sequence[ReplyPart], completed_calls: Sequence[ToolCallRequest],
    *, template_reader: Callable[[str], str],
) -> list[dict[str, Any]]:
    messages = list(original_messages)
    text = reply_body_text(parts)
    reasoning = reply_reasoning_text(parts)
    if text or reasoning:
        assistant: dict[str, Any] = {"role": "assistant", "content": text or " "}
        if reasoning:
            assistant["reasoning_content"] = reasoning
        messages.append(assistant)

    continuation = template_reader("llm/stream_resume.txt")
    if completed_calls:
        # 尚未执行的调用不能作为 assistant.tool_calls 发送，否则协议会要求伪造结果。
        calls = [{"id": call.id, "name": call.name, "arguments": call.arguments} for call in completed_calls]
        continuation += "\n\nThe following function calls were already generated but not executed. Do not repeat them.\n"
        continuation += json.dumps(calls, ensure_ascii=False, allow_nan=False)
    messages.append({"role": "user", "content": continuation})
    return messages


def _plain_reasoning(extra: dict[str, Any]) -> str | None:
    value = extra.get("reasoning_content") or extra.get("reasoning")
    if value is not None and not isinstance(value, str):
        raise ValueError("Chat Completions reasoning content must be text")
    return value


def _local_tool_names(tools: list[dict[str, Any]] | None) -> set[str] | None:
    return None if tools is None else {tool["function"]["name"] for tool in tools if tool["type"] == "function"}


def _parse_arguments(raw: str) -> JSONObject:
    arguments = json.loads(raw)
    if not isinstance(arguments, dict):
        raise ValueError("Chat Completions function arguments must be a JSON object")
    validate_json_value(arguments)
    return arguments


def _tool_request(
    call_id: str, name: str, arguments: JSONObject, local_names: set[str] | None,
) -> ToolCallRequest:
    if local_names is None:
        raise ValueError(f"Tool-free Chat Completions request returned a function call {name!r}")
    rejection = None if name in local_names else (
        f"No local function {name!r} was advertised for this request. Check the available tools."
    )
    return ToolCallRequest(id=call_id, name=name, arguments=arguments, dispatch_error=rejection)


def _extract_tool_calls(
    message: ChatCompletionMessage, used_ids: set[str], local_names: set[str] | None,
) -> list[ToolCallRequest]:
    calls: list[ToolCallRequest] = []
    for tool in message.tool_calls or ():
        if tool.type != "function":
            raise ValueError(f"Unsupported Chat Completions tool call type {tool.type!r}")
        if not tool.id or tool.id in used_ids or not tool.function.name.strip():
            raise ValueError("Invalid or conflicting Chat Completions function call")
        used_ids.add(tool.id)
        calls.append(_tool_request(tool.id, tool.function.name, _parse_arguments(tool.function.arguments), local_names))
    return calls


def create_llm_client(profile: LLMProfile) -> OpenAILLMClient:
    return OpenAILLMClient(
        api_key=profile.api_key or os.environ.get("OPENAI_API_KEY", ""),
        base_url=profile.base_url,
        model=profile.model,
        temperature=profile.temperature,
        max_output_tokens=profile.max_output_tokens,
        reasoning_effort=profile.reasoning_effort,
        default_headers=profile.default_headers,
        client_kwargs=profile.client_kwargs,
        profile_name=profile.name,
    )
