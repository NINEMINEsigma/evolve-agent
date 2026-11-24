"""OpenAI 兼容的 LLM 客户端。

提供两个接口：
  - ``chat()`` — 非流式请求，返回完整 :class:`LLMResponse`
  - ``chat_stream()`` — 流式请求，逐块 yield :class:`StreamChunk`

使用 ``openai`` SDK。配置来自 RuntimeContext
（api_key、base_url、model、temperature、max_tokens），
密钥通过环境变量兜底（``OPENAI_API_KEY``）。
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from copy import deepcopy
from typing import* # type: ignore

import httpcore
import httpx
import openai

from abstract.llm.client import BaseLLMClient
from entity.error import LLMAPIStatusError, LLMStreamInterrupted
from llm_clients.formats import messages_to_openai_list, to_openai_message
from abstract.llm.history_context import HistoryContext
from llm_clients.chat_reasoning import chat_content, merge_detail_deltas
from util.assistant_content import reasoning_text, source_identity
from system.templates import read_template
from entity.history_type import History
from entity.puretype import JSONObject, LLMProfile, LLMResponse, StreamChunk, ToolCallDelta, ToolCallDeltaPhase, ToolCallRequest, Usage
from entity.constant import TOOL_RESULT_PREVIEW_CHARS, LLM_RETRY_COUNT, BACKOFF_BASE, LLM_DEFAULT_REASONING_EFFORT

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 客户端
# ---------------------------------------------------------------------------


class OpenAILLMClient(BaseLLMClient):
    """OpenAI SDK 的薄封装。

    接收 ``api_key``、``base_url``、``model``、``temperature``、
    ``max_output_tokens``、``reasoning_effort`` 等具体参数。
    ``api_key`` 兜底到 ``OPENAI_API_KEY`` 环境变量。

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
                "No LLM API key configured — set OPENAI_API_KEY env var "
                "or pass it via constructor"
            )

        # SDK边界接受动态关键字，保持JSON值不变，不预判名称或重名。
        sdk_kwargs: dict[str, Any] = deepcopy(client_kwargs) if client_kwargs is not None else {}
        self._client: openai.AsyncOpenAI = openai.AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            default_headers=deepcopy(default_headers) if default_headers is not None else {},
            **sdk_kwargs,
        )
        self._model: str = model
        self._source = source_identity("chat", str(self._client.base_url), model, profile_name)
        self._temperature: float = temperature
        self._max_tokens: int = max_output_tokens
        self._reasoning_effort: str = reasoning_effort or LLM_DEFAULT_REASONING_EFFORT

    async def aclose(self) -> None:
        """Close the SDK connection pool after active operations finish."""
        await self._client.close()

    # -- 内部消息转换 --------------------------------------------------

    # -- 公开 API ----------------------------------------------------------

    def _build_kwargs(
        self,
        messages: list[dict[str, Any]],
        tools: Optional[list[dict[str, Any]]] = None,
        stream: bool = False,
        response_format: Optional[dict[str, str]] = None,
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
            # 强制要求 provider 在流末尾返回 usage，否则无法统计上下文占用。
            kwargs["stream_options"] = {"include_usage": True}
        if tools:
            kwargs["tools"] = tools
        if require_tool_call:
            kwargs["tool_choice"] = "required"
        kwargs["reasoning_effort"] = self._reasoning_effort
        if response_format:
            kwargs["response_format"] = response_format
        return kwargs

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
        """发送聊天请求，返回结构化响应。

        对 transient 网络错误（连接中断、超时、限流、5xx）
        自动进行指数退避重试，最多 ``LLM_RETRY_COUNT`` 次。

        客户端从 History 构造角色视图，在 SDK 边界编码为 Chat Completions 请求。
        *tools* 为可选的 OpenAI 格式工具 schema 列表。

        返回包含 assistant 内容和工具调用的 :class:`LLMResponse`。
        """
        view = await self.prepare_context(history, character, context)
        messages_dict = messages_to_openai_list(
            view.messages, current_character_agent=character,
            last_user_message=view.last_user_message,
            source=self._source,
            template_reader=read_template,
        )
        # _log_multimodal_content(messages_dict)
        kwargs = self._build_kwargs(
            messages_dict, tools, stream=False,
            response_format=response_format,
            require_tool_call=require_tool_call,
        )

        for attempt in range(LLM_RETRY_COUNT):
            try:
                completion: Any = await self._client.chat.completions.create(**kwargs)
                if not completion.choices:
                    raise RuntimeError("LLM returned empty choices list")
                choice: Any = completion.choices[0]
                msg: Any = choice.message

                reasoning_value = _extract_reasoning(msg)
                calls = _extract_tool_calls(msg)
                text = _extract_content(msg)
                rich = chat_content(self._source, text, reasoning_value, (msg.model_extra or {}).get("reasoning_details") or [], calls)
                return LLMResponse(
                    content=text,
                    assistant_content=rich, tool_calls=calls,
                    finish_reason=_extract_finish_reason(choice, "stop") or "stop",
                    reasoning_content=reasoning_text(rich) if rich else reasoning_value,
                    usage=_extract_usage(completion),
                )
            except (
                openai.APIConnectionError,
                openai.APITimeoutError,
                openai.RateLimitError,
                openai.InternalServerError,
            ) as exc:
                if attempt < LLM_RETRY_COUNT - 1:
                    wait: float = BACKOFF_BASE * (2 ** attempt)
                    logger.warning(
                        "LLM transient error (attempt %d/%d): %s. Retrying in %.1fs...",
                        attempt + 1, LLM_RETRY_COUNT, exc, wait,
                    )
                    await asyncio.sleep(wait)
                else:
                    logger.error("LLM transient error exhausted all %d retries: %s", LLM_RETRY_COUNT, exc)
                    raise exc
            except Exception as exc:
                # 非 transient 异常（如认证失败、BadRequestError 等）立即抛出；
                # SDK 状态错误归一化为 abstract 层异常，上层不依赖 SDK 异常族。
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
    ) -> AsyncIterator[StreamChunk]:
        """发送流式聊天请求，逐块返回增量内容。

        支持 content、reasoning_content 的增量输出，以及 tool_calls 的
        完整累积输出。流结束时会发出一个带 ``finish_reason`` 的空 chunk。

        当底层连接在流传输过程中中断时，会尝试把已收到的内容拼回 prompt
        并重新发起请求，让 LLM 从断点继续生成（应用层伪续传）。
        """
        view = await self.prepare_context(history, character, context)
        messages_dict = messages_to_openai_list(
            view.messages, current_character_agent=character,
            last_user_message=view.last_user_message,
            source=self._source,
            template_reader=read_template,
        )
        # _log_multimodal_content(messages_dict)
        original_messages: list[dict[str, Any]] = list(messages_dict)
        state: dict[str, Any] = {
            "details": {},
            "content": "",
            "reasoning": "",
            "completed_tool_calls": [],
            "pending_tool_buffers": {},
            "finish_reason": None,
        }

        for attempt in range(LLM_RETRY_COUNT):
            resume_messages = (
                original_messages
                if not (state["content"] or state["reasoning"] or state["completed_tool_calls"])
                else _build_resume_messages(original_messages, state)
            )
            try:
                kwargs = self._build_kwargs(
                    resume_messages, tools, stream=True,
                    response_format=response_format,
                    require_tool_call=require_tool_call,
                )
                async with await self._client.chat.completions.create(**kwargs) as stream:
                    async for chunk in self._consume_one_stream(stream, state):
                        yield chunk
                return
            except LLMStreamInterrupted:
                logger.warning(
                    "LLM stream interrupted (attempt %d/%d), resuming from breakpoint...",
                    attempt + 1,
                    LLM_RETRY_COUNT,
                )
                if attempt < LLM_RETRY_COUNT - 1:
                    wait: float = BACKOFF_BASE * (2 ** attempt)
                    await asyncio.sleep(wait)
                else:
                    logger.error("LLM stream resume attempts exhausted")
                    yield StreamChunk(
                        error="LLM stream interrupted and resume attempts exhausted."
                    )
                    return
            except (
                openai.APIConnectionError,
                openai.APITimeoutError,
                openai.RateLimitError,
                openai.InternalServerError,
            ) as exc:
                if attempt < LLM_RETRY_COUNT - 1:
                    wait = BACKOFF_BASE * (2 ** attempt)
                    logger.warning(
                        "LLM stream transient error (attempt %d/%d): %s. Retrying in %.1fs...",
                        attempt + 1,
                        LLM_RETRY_COUNT,
                        exc,
                        wait,
                    )
                    await asyncio.sleep(wait)
                else:
                    logger.error(
                        "LLM stream transient error exhausted all %d retries: %s",
                        LLM_RETRY_COUNT,
                        exc,
                    )
                    yield StreamChunk(error=f"{exc}")
                    return
            except openai.APIStatusError as exc:
                # 非 transient 的 HTTP 状态错误（如 400、401）立即报告
                logger.error("LLM stream API status error: %s", exc)
                yield StreamChunk(error=f"{exc}")
                return
            except Exception as exc:
                logger.exception("LLM stream unexpected error")
                yield StreamChunk(error=f"{exc}")
                return

    async def _consume_one_stream(
        self,
        stream: Any,
        state: dict[str, Any],
    ) -> AsyncIterator[StreamChunk]:
        """消费单条流，更新状态并产出增量。

        遇到可恢复网络错误时抛出 ``LLMStreamInterrupted``，由 ``chat_stream``
        外层决定是否续传；正常结束时 yield finish chunk。

        tool_call 增量语义：
        ``pending_tool_buffers`` 在每次新流开始时重置为空 dict，
        ``completed_tool_indices`` 为每流局部集合。未完成的 idx 在续流中
        重新"首见"从而重发 START——前端按 START 重置对应 key 的打字机缓冲。
        已完成的 tool_call 不会重发增量：它们已被 ``_build_resume_messages``
        拼入续传 prompt，LLM 在续流中不再生成。
        """
        content_buffer: str = state["content"]
        reasoning_buffer: str = state["reasoning"]
        # 每次新流都清空未完成的 tool_call buffer；已完成的由 completed_tool_calls 保留
        state["pending_tool_buffers"] = {}
        tool_buffers: dict[int, dict[str, Any]] = state["pending_tool_buffers"]
        completed_tool_indices: set[int] = set()
        pending_finish_reason: str | None = None
        pending_finish_usage: Usage | None = None

        try:
            async for chunk in stream:
                if not chunk.choices and getattr(chunk, "usage", None):
                    yield StreamChunk(usage=_extract_usage(chunk))
                    continue

                choice = chunk.choices[0] if chunk.choices else None
                if choice is None:
                    continue
                delta = choice.delta
                if delta is None:
                    continue

                content_delta = _extract_content(delta)
                reasoning_delta = _extract_reasoning(delta) or ""
                details = (delta.model_extra or {}).get("reasoning_details") or []
                merge_detail_deltas(state["details"], details)
                if not reasoning_delta:
                    reasoning_delta = "".join(part.get("text") or part.get("summary") or "" for part in details)

                if content_delta:
                    content_buffer += content_delta
                    state["content"] = content_buffer
                    yield StreamChunk(content_delta=content_delta)

                if reasoning_delta:
                    reasoning_buffer += reasoning_delta
                    state["reasoning"] = reasoning_buffer
                    yield StreamChunk(
                        reasoning_delta=reasoning_delta,
                    )

                # 累积 tool_calls
                for idx, tc_id, name_delta, args_delta in _iter_delta_tool_calls(delta):
                    if idx in completed_tool_indices:
                        continue
                    is_new = idx not in tool_buffers
                    buf = tool_buffers.setdefault(idx, {
                        "id": "",
                        "name": "",
                        "arguments": "",
                    })
                    if tc_id:
                        buf["id"] = tc_id
                    if name_delta:
                        buf["name"] += name_delta
                    if is_new:
                        yield StreamChunk(tool_call_delta=ToolCallDelta(
                            id=buf["id"], index=idx, name=buf["name"],
                            phase=ToolCallDeltaPhase.START,
                        ))
                    if args_delta:
                        buf["arguments"] += args_delta
                        yield StreamChunk(tool_call_delta=ToolCallDelta(
                            id=buf["id"], index=idx, args_delta=args_delta,
                            phase=ToolCallDeltaPhase.APPEND,
                        ))

                # 某些 provider 会提前发送 finish_reason，此时 arguments 可能尚未
                # 累积完成。这里只记录 finish_reason，不提前 yield tool_call，
                # 等到流真正结束后再兜底输出所有未完成的 tool_call。
                finish = _extract_finish_reason(choice, None)
                if finish:
                    pending_finish_reason = finish
                    pending_finish_usage = _extract_usage(chunk)

        except Exception as exc:
            if _is_retriable_stream_error(exc):
                if state["details"]:
                    raise RuntimeError("Stream interrupted within a structured reasoning turn") from exc
                # 把已经完整累积的 tool_call 固化为已完成，未完成的丢弃
                for idx, buf in tool_buffers.items():
                    if idx in completed_tool_indices:
                        continue
                    if buf["id"] and buf["name"]:
                        completed_tool_indices.add(idx)
                        state["completed_tool_calls"].append(
                            ToolCallRequest(
                                id=buf["id"],
                                name=buf["name"],
                                arguments=_safe_json_parse(buf["arguments"]),
                            )
                        )
                state["pending_tool_buffers"] = tool_buffers
                state["finish_reason"] = pending_finish_reason
                raise LLMStreamInterrupted() from exc
            raise

        # 流正常结束：先 yield DONE 增量，再 yield 所有未完成的 tool_call，再 yield finish_reason
        for idx, buf in tool_buffers.items():
            if idx in completed_tool_indices:
                continue
            if buf["id"] and buf["name"]:
                completed_tool_indices.add(idx)
                yield StreamChunk(tool_call_delta=ToolCallDelta(
                    id=buf["id"], index=idx, phase=ToolCallDeltaPhase.DONE,
                ))
                tc = ToolCallRequest(
                    id=buf["id"],
                    name=buf["name"],
                    arguments=_safe_json_parse(buf["arguments"]),
                )
                state["completed_tool_calls"].append(tc)
                yield StreamChunk(tool_call=tc)

        state["pending_tool_buffers"] = tool_buffers

        if pending_finish_reason:
            # 避免零值 usage 覆盖 usage-only chunk 已发出的真实 token 数
            finish_usage = (
                pending_finish_usage
                if pending_finish_usage is not None and pending_finish_usage.total_tokens > 0
                else None
            )
            yield StreamChunk(
                finish_reason=pending_finish_reason,
                assistant_content=chat_content(self._source, state["content"], state["reasoning"],
                                               list(state["details"].values()), state["completed_tool_calls"]),
                usage=finish_usage,
            )
        elif state["details"]:
            raise RuntimeError("Structured reasoning stream ended without a finish reason")


# ---------------------------------------------------------------------------
# 续传 / 重试辅助
# ---------------------------------------------------------------------------


def _convert_status_error(exc: Exception) -> Exception:
    """把 openai SDK 的 APIStatusError 归一化为 abstract 层 LLMAPIStatusError。

    非 SDK 状态异常原样返回，由上层按原生异常处理。transient（连接/超时/
    限流/5xx）重试耗尽路径不经此转换，原生上抛。
    """
    if isinstance(exc, openai.APIStatusError):
        return LLMAPIStatusError(f"{exc}", status_code=exc.status_code)
    return exc


def _is_retriable_stream_error(exc: Exception) -> bool:
    """判断异常是否为流式传输过程中可恢复的网络错误。"""
    retriable_types: tuple[type[Exception], ...] = (
        openai.APIConnectionError,
        openai.APITimeoutError,
        openai.InternalServerError,
    )
    if isinstance(exc, retriable_types):
        return True
    if isinstance(exc, (httpx.ReadError, httpx.ConnectError, httpx.TimeoutException)):
        return True
    if isinstance(exc, (httpcore.ReadError, httpcore.ConnectError, httpcore.ConnectTimeout)):
        return True
    return False


def _build_resume_messages(
    original_messages: list[dict[str, Any]],
    state: dict[str, Any],
) -> list[dict[str, Any]]:
    """根据已收状态构造续传 messages。

    在原消息列表后追加 assistant 消息（包含已生成的 content/reasoning/
    completed-tool-calls），再追加一条 user 提示让 LLM 从断点继续。
    """
    messages: list[dict[str, Any]] = list(original_messages)
    assistant_content: str = state.get("content", "")
    assistant_reasoning: str | None = state.get("reasoning") or None
    completed_tool_calls: list[ToolCallRequest] = state.get("completed_tool_calls", [])

    # Build assistant message via entity + formatter instead of raw dict
    from entity.messages import ToolCall as MsgToolCall
    from entity.messages import CharacterConversationMessage as EntityCharConvMsg
    from entity.puretype import Role

    msg_tool_calls: list[MsgToolCall] = [
        MsgToolCall.from_request(tc)
        for tc in completed_tool_calls
    ] if completed_tool_calls else []

    assistant_entity = EntityCharConvMsg(
        role=Role.ASSISTANT,
        character_name="",
        content=assistant_content or " ",
        reasoning=assistant_reasoning,
        tool_calls=msg_tool_calls or None,
    )
    converted = to_openai_message(
        assistant_entity, current_character_agent="", template_reader=read_template,
    )
    if converted:
        messages.append(converted)

    # User resume prompt via entity + formatter
    from entity.messages import BaseMessage as EntityMsg
    user_entity = EntityMsg(
        role=Role.USER,
        content=read_template("llm/stream_resume.txt"),
    )
    converted_user = to_openai_message(
        user_entity, current_character_agent="", template_reader=read_template,
    )
    if converted_user:
        messages.append(converted_user)

    return messages


# ---------------------------------------------------------------------------
# 内部辅助函数
# ---------------------------------------------------------------------------


def _log_multimodal_content(messages: list[dict[str, Any]]) -> None:
    """诊断日志：打印每条消息 content 的 block 类型，确认 multimodal block 是否被正确传递。"""
    for i, m in enumerate(messages):
        c = m.get("content")
        if isinstance(c, str):
            continue
        if isinstance(c, list):
            types: list[str] = []
            audio_info: list[str] = []
            for b in c:
                if isinstance(b, dict):
                    bt = b.get("type", "?")
                    types.append(bt)
                    if bt == "input_audio":
                        ia = b.get("input_audio", {})
                        if isinstance(ia, dict):
                            audio_info.append(
                                f"format={ia.get('format', '?')} data_len={len(str(ia.get('data', '')))}"
                            )
            if types:
                logger.info(
                    "LLM request msg[%d] role=%s content_types=%s audio=%s",
                    i, m.get("role", "?"), types, audio_info,
                )
        else:
            logger.info(
                "LLM request msg[%d] role=%s content_type=%s",
                i, m.get("role", "?"), type(c).__name__,
            )


def _extract_content(obj: Any) -> str:
    """从 message/delta 对象中提取 assistant content。

    部分 provider 或 SDK 版本可能不暴露 ``content`` 字段，统一做防御式提取。
    """
    if obj is None:
        return ""
    return getattr(obj, "content", None) or ""


def _extract_reasoning(obj: Any) -> str | None:
    """从 OpenAI SDK 的 delta/message 对象中提取 reasoning 内容。

    不同 provider / SDK 版本对 reasoning 字段的命名和暴露方式不同：
      - DeepSeek: ``reasoning_content``
      - 某些 OpenAI 兼容接口: ``reasoning``
      - 标准 OpenAI ``ChoiceDelta``: 可能不存在该字段

    统一在此函数内做防御式提取，上层无需关心兼容细节，也便于
    后续升级为按 provider 配置的适配器模式。
    """
    if obj is None:
        return None
    for attr in ("reasoning_content", "reasoning"):
        value = getattr(obj, attr, None)
        if value:
            return value
    return None


def _extract_usage(obj: Any) -> Usage:
    """从 completion/chunk 对象中提取 token 消耗。

    某些 provider 在流式最终帧或特定错误场景下可能不返回 ``usage``，
    统一返回零值 ``Usage()`` 作为兜底。
    """
    if obj is None:
        return Usage()
    usage = getattr(obj, "usage", None)
    if usage is None:
        return Usage()
    return Usage(
        prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
        completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
        total_tokens=getattr(usage, "total_tokens", 0) or 0,
    )


def _extract_finish_reason(choice: Any, default: str|None) -> str|None:
    """从 choice 对象中提取 finish_reason，缺失时返回默认值。"""
    if choice is None:
        return default
    return getattr(choice, "finish_reason", None) or default


def _safe_json_parse(raw: str) -> dict[str, Any]:
    import dirtyjson

    # 无参数工具的 arguments 可能为空字符串或仅含空白；
    # 规范上应为 "{}", 但部分 OpenAI 兼容接口/模型返回 ""。
    if isinstance(raw, str) and raw.strip() == "":
        return {}

    try:
        result = dirtyjson.loads(raw)
        if isinstance(result, dict):
            return result
    except Exception as exc:
        logger.warning(
            "Failed to parse tool call arguments (%d chars): %s: %s",
            len(raw), type(exc).__name__, exc,
        )
        return {
            "_parse_error": True,
            "_parse_error_type": type(exc).__name__,
            "_parse_error_msg": str(exc),
            "_raw_preview": raw[:TOOL_RESULT_PREVIEW_CHARS],
        }

    logger.warning(
        "Failed to parse tool call arguments (%d chars): %s …",
        len(raw), raw[:300],
    )
    return {"_parse_error": True, "_raw_preview": raw[:TOOL_RESULT_PREVIEW_CHARS]}


def _parse_tool_call(tc: Any) -> ToolCallRequest | None:
    """从完整的 tool_call 对象解析为 ToolCall。

    对字段缺失做防御式处理：``id``、``function.name`` 任一缺失时返回 ``None``。
    """
    if tc is None:
        return None
    tc_id = getattr(tc, "id", None)
    function = getattr(tc, "function", None)
    if not tc_id or not function:
        return None
    name = getattr(function, "name", None)
    if not name:
        return None
    arguments = getattr(function, "arguments", None) or ""
    return ToolCallRequest(
        id=tc_id,
        name=name,
        arguments=_safe_json_parse(arguments),
    )


def _extract_tool_calls(obj: Any) -> list[ToolCallRequest]:
    """从 message 对象中提取完整的 tool_calls 列表。"""
    if obj is None:
        return []
    tool_calls = getattr(obj, "tool_calls", None)
    if not tool_calls:
        return []
    result: list[ToolCallRequest] = []
    for tc in tool_calls:
        parsed = _parse_tool_call(tc)
        if parsed:
            result.append(parsed)
    return result


def _iter_delta_tool_calls(
    delta: Any,
) -> Iterator[tuple[int, str | None, str | None, str | None]]:
    """从 ChoiceDelta 的 tool_calls 增量中安全提取片段。

    返回 ``(index, id, name_delta, arguments_delta)`` 元组。任意字段缺失时以
    ``None`` 占位，避免直接访问 ``tc.function.name`` 等可能不存在的属性。
    """
    if delta is None:
        return
    tool_calls = getattr(delta, "tool_calls", None)
    if not tool_calls:
        return
    for tc in tool_calls:
        idx = getattr(tc, "index", None)
        if idx is None:
            continue
        tc_id = getattr(tc, "id", None) or None
        function = getattr(tc, "function", None)
        name_delta = None
        arguments_delta = None
        if function is not None:
            name_delta = getattr(function, "name", None) or None
            arguments_delta = getattr(function, "arguments", None) or None
        yield idx, tc_id, name_delta, arguments_delta


# ---------------------------------------------------------------------------
# 模块工厂
# ---------------------------------------------------------------------------


def create_llm_client(profile: LLMProfile) -> OpenAILLMClient:
    """
    按 profile 构造 OpenAI 兼容 LLM 客户端。
    """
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
