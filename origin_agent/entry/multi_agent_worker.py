"""
MultiAgentWorker — 单 Agent tool loop 执行器。

在多 Agent 协作模式中，每个被指定响应的 Agent 通过本 worker
执行完整的 tool loop：LLM → tool_calls → 工具执行 → 结果追加 → 循环，
最终以自然语言 + DSL 路由标签输出（@visible(...) / @response(...)）。
"""

from __future__ import annotations

from interface.runtime_system import IRuntimeSystem
from interface.tool_registry import IToolRegistry

import json
import logging
import time
import re
import uuid
from typing import Any, Callable, TYPE_CHECKING
from system.llm_clients import LLMClientScope

from entity.puretype import AgentResponse, WorkerResult
from entity.puretype.soul import AgentRequestSnapshot
from entity.error import MainAgentIdentityConflictError
from interface.session_manager import ISessionManager
from system.session_goals.prompt import build_goal_state_block

from entity.puretype import (
    Role,
    MessageMetrics,
    LLMProfile,
    HistoryRowLink,
    SessionHistoryRowKind,
    MainSessionActivityPhase,
    ActivityEventKind,
    ActivityEventPhase,
    ActivityEventStatus,
)
from entity.gentype import RefWrapper
from entity.messages import ToolResultMessage, CharacterConversationMessage, CharacterSystemMessage, FunctionCall, ToolCall as HistoryToolCall, BaseMessage
from entity.constant import (
    LOG_PREVIEW_CHARS,
    ALL_AGENTS_CHARACTER_REF_NAME,
    MULTI_AGENT_ROUTING_TAG_VISIBLE,
    MULTI_AGENT_ROUTING_TAG_RESPONSE,
    MULTI_AGENT_ROUTING_RESPONSE_NONE,
    MULTI_AGENT_ROUTING_RESPONSE_NULL,
    DYNAMIC_SANDBOX_MANAGEMENT_TOOL_NAMES,
)
from entry.base_agent_loop import BaseAgentLoop, IMainSessionLoop, ToolContext
from entry.stream_consumer import StreamConsumer
from entry.history_projection import history_row_id, has_visible_history_message_row
from entry.stream_history_link import emit_history_links, emit_stream_history_link, tool_card_live_id
from entry.tool_executor import ToolExecutor, _interrupted_result
from entity.error import ApplicationStoppingError, LifecycleFailure
from system.lifecycle import requires_lifecycle_propagation
from entry.agent_support.multimodal import prepare_main_multimodal_request
import asyncio

if TYPE_CHECKING:
    from entry.tool_post_dispatch import PreparedToolResult
    from interface.agent_sink import IAgentSink
    from entity.puretype import LLMResponse

logger = logging.getLogger(__name__)


class MultiAgentWorker:
    """单个 Agent 的 tool loop 执行器。

    在独立上下文中执行 LLM → tool_calls → 工具执行 → 循环，
    最终输出自然语言 + DSL 路由标签。

    参数:
        character_name: 当前 Agent 的角色名
        system_prompt: Agent 的系统提示词
        history: 该 Agent 视角的 History 视图（已过滤的 OpenAI 消息列表）
        tools: 该 Agent 可用的工具定义列表
        llm_client: LLM 客户端（需支持 chat_stream）
        sink: 前端流式输出 sink
        loop: 所属 MultiAgentLoop 实例（用于工具审批和执行）
    """

    def __init__(
        self,
        *,
        character_name: str,
        request_provider: Callable[[], AgentRequestSnapshot],
        tools: list[dict[str, Any]],
        sink: IAgentSink,
        loop: IMainSessionLoop,
        round_id: str,
        activity_id: str,
        input_sequences: list[int],
        required_character_name: str | None = None,
        ) -> None:
        self.character_name: str = character_name
        self._request_provider = request_provider
        self._required_character_name = required_character_name
        self._tools: list[dict[str, Any]] = tools
        self._sink: IAgentSink = sink
        self._loop: IMainSessionLoop = loop
        self._round_id: str = round_id
        self._activity_id: str = activity_id
        self._input_sequences: list[int] = list(input_sequences)
        # 流式消费器：每轮 LLM 调用会生成独立 stream_id，避免多轮文本互相覆盖
        self._stream_consumer = StreamConsumer(
            sink=self._sink,
            cancel_event=self._loop.loop.cancel_event,
        )
        # 工具执行器：复用 ParentAgentLoop 的统一执行逻辑
        self._tool_executor = ToolExecutor(loop=self._loop)
        self._turn_counter: RefWrapper[int] = RefWrapper(value=0)
        self._tool_executor.set_turn_counter(self._turn_counter)
        # 累计 token 消耗与最近一次上下文 token 数
        self._total_token_usage: int = 0
        self._last_prompt_tokens: int = 0
        # 已配对的 (session_id, msg_index, metrics) 列表，run() 开头重置
        self._collected_metrics: list[tuple[str, int, MessageMetrics]] = []

    @property
    def total_token_usage(self) -> int:
        """返回该 worker 累计消耗的 total_tokens。"""
        return self._total_token_usage

    @property
    def last_prompt_tokens(self) -> int:
        """返回该 worker 最近一次 LLM 调用的 prompt_tokens。"""
        return self._last_prompt_tokens

    @staticmethod
    def _parse_routing_tags(text: str) -> AgentResponse:
        """从自然语言文本中旁路解析 DSL 路由标签。

        支持格式：
        - @visible(Noire, 杏)
        - @response(Noire)
        - @response(none)
        - @visible(all) / @visible(all-agents)

        content 保留原始全文（含标签），不剥离、不修改。
        visible_characters / response_characters 作为旁路结构化字段返回。
        若未命中任何标签，二者均为空列表（由外层补全默认值）。
        """
        if not text:
            return AgentResponse(content="", visible_characters=[], response_characters=[])

        # 匹配 @visible(...) 或 @response(...)
        tag_pattern = re.compile(r"@(\w+)\((.*?)\)")
        visible_characters: list[str] = []
        response_characters: list[str] = []

        def split_names(payload: str) -> list[str]:
            return [n.strip() for n in payload.split(",") if n.strip()]

        def process_match(match: re.Match) -> str:
            nonlocal visible_characters, response_characters
            key = match.group(1).lower()
            payload = match.group(2).strip()
            if key == MULTI_AGENT_ROUTING_TAG_VISIBLE:
                if payload.lower() == ALL_AGENTS_CHARACTER_REF_NAME:
                    visible_characters = [ALL_AGENTS_CHARACTER_REF_NAME]
                else:
                    # 累积合并多个 @visible 标签，去重
                    visible_characters.extend(
                        n for n in split_names(payload) if n not in visible_characters
                    )
            elif key == MULTI_AGENT_ROUTING_TAG_RESPONSE:
                if payload.lower() in (MULTI_AGENT_ROUTING_RESPONSE_NONE, MULTI_AGENT_ROUTING_RESPONSE_NULL, ""):
                    # 遇到 none/null 清空之前累积的 response
                    response_characters = []
                else:
                    # 累积合并多个 @response 标签，去重
                    response_characters.extend(
                        n for n in split_names(payload) if n not in response_characters
                    )
            # 保留原文：返回匹配的原始文本，不做替换
            return match.group(0)

        # 旁路提取路由标签值，content 保留原始全文
        tag_pattern.sub(process_match, text)

        return AgentResponse(
            content=text,
            visible_characters=visible_characters,
            response_characters=response_characters,
        )

    async def _emit_stream_done(
        self,
        session_id: str,
        stream_id: str,
        finish_reason: str,
        *,
        content: str = "",
        metrics: MessageMetrics | None = None,
        started_at: float,
        ) -> None:
        await self._sink.emit_stream_done(
            session_id,
            stream_id,
            finish_reason,
            content=content,
            metrics=metrics,
        )
        status = (
            ActivityEventStatus.interrupted
            if finish_reason == "cancelled"
            else ActivityEventStatus.failed
            if finish_reason == "error"
            else ActivityEventStatus.succeeded
        )
        self._loop.record_activity_event(
            ActivityEventKind.agent_response,
            ActivityEventPhase.completed,
            status,
            activity_id=self._activity_id,
            input_sequences=self._input_sequences,
            stream_id=stream_id,
            character_name=self.character_name,
            duration_ms=max(0, int((time.monotonic() - started_at) * 1000)),
        )

    async def run(self, *, require_tool_call: bool = False) -> WorkerResult:
        scope = LLMClientScope(
            self._loop.loop.app.get_system(IRuntimeSystem),
            owner=f"multi:{self._loop.loop.session_id}:{self.character_name}",
        )
        primary_error: BaseException | None = None
        try:
            return await self._run(scope, require_tool_call=require_tool_call)
        except BaseException as error:
            primary_error = error
            raise
        finally:
            failures: list[BaseException] = []
            for cleanup in (
                scope.close,
                lambda: self._loop.loop.end_agentspace_round(self.character_name, self._round_id),
            ):
                try:
                    cleanup()
                except BaseException as error:
                    failures.append(error)
            if failures:
                if primary_error is not None:
                    failures.insert(0, primary_error)
                if len(failures) == 1:
                    raise failures[0]
                raise BaseExceptionGroup("Multi-Agent reply and cleanup failed", failures)

    async def _run(self, scope: LLMClientScope, *, require_tool_call: bool) -> WorkerResult:
        """执行完整的 tool loop + DSL 路由标签输出。

        流程:
        1. 插入 system_prompt 到消息列表头部
        2. 循环: LLM 调用 → 检查 tool_calls → 执行工具 → 追加结果
        3. 当 LLM 返回纯文本时 → 解析 DSL 标签 → 推送干净内容到前端 → 返回 WorkerResult
        """
        stream_id = ""  # 兜底初值：若循环体未执行，_error_result 会自动生成
        stream_started_at = time.monotonic()
        self._turn_counter.value = 0
        self._collected_metrics = []
        first_request_pending = require_tool_call
        while True:
            max_tool_turns = self._loop.loop.max_tool_turns
            if self._loop.loop.is_tool_turn_limit_reached(self._turn_counter.value):
                break
            self._loop.loop.app.get_system(IRuntimeSystem).require_running()
            try:
                request_snapshot = self._request_provider()
            except MainAgentIdentityConflictError as error:
                return await self._error_result(str(error), collected_metrics=self._collected_metrics)
            await self._loop.publish_main_agent_identity()
            if self._required_character_name is not None and request_snapshot.character_name != self._required_character_name:
                await self._loop.report_unavailable_dynamic_target(self._required_character_name)
                return WorkerResult(character_name=self.character_name, parsed_json=AgentResponse(), stop_cascade=True)
            if request_snapshot.character_name != self.character_name:
                self._loop.loop.end_agentspace_round(self.character_name, self._round_id)
                self.character_name = request_snapshot.character_name
                self._round_id = self._loop.loop.begin_agentspace_round(self.character_name)
            definitions = self._loop.loop.app.get_system(IToolRegistry).get_definitions_for_loaded_toolsets(
                self._loop.get_tool_availability_scope(), self._loop.loop.get_loaded_toolsets(),
            )
            self._tools = self._loop.loop.filter_tools_for_actor(definitions, self.character_name)
            if not self._loop.is_primary_agent(self.character_name):
                self._tools = [
                    definition for definition in self._tools
                    if (definition.get("function") or {}).get("name") not in DYNAMIC_SANDBOX_MANAGEMENT_TOOL_NAMES
                ]
            await self._loop.loop.prepare_mod_context()
            turn = self._turn_counter.value
            # 每轮 LLM 调用使用独立 stream_id，确保前端把本轮文本固化为独立消息
            stream_id = f"multi_{self.character_name}_{uuid.uuid4().hex[:8]}_{turn}"
            stream_started_at = time.monotonic()
            self._loop.record_activity_event(
                ActivityEventKind.agent_response,
                ActivityEventPhase.started,
                ActivityEventStatus.active,
                activity_id=self._activity_id,
                input_sequences=self._input_sequences,
                stream_id=stream_id,
                character_name=self.character_name,
            )
            if self._loop.loop.is_interrupted():
                return await self._error_result(
                    "Interrupted",
                    stream_id=stream_id,
                    started_at=stream_started_at,
                    collected_metrics=self._collected_metrics,
                )

            self._loop.loop.set_main_session_activity_phase(
                self._activity_id,
                MainSessionActivityPhase.waiting_first_token,
                stream_id=stream_id,
                character_name=self.character_name,
            )

            logger.info(
                "MultiAgentWorker turn start | session=%s character=%s turn=%d messages_len=%d",
                self._loop.loop.session_id, self.character_name, turn, self._loop.loop.history.count,
            )

            # 多模态块预检：检测 messages 中的 ImageBlock/AudioBlock/VideoBlock，
            # 自动探查能力，不支持时转发借用并替换为描述文本。
            # 预检失败（含无法转发）不穿透级联，转为 worker 错误结果对前端可见。
            try:
                request_profile = request_snapshot.llm_profile
                if request_profile is None:
                    return await self._error_result(
                        "No LLM Profile is selected.", stream_id=stream_id,
                        started_at=stream_started_at, collected_metrics=self._collected_metrics,
                    )
                client = scope.get_client(request_profile)
                from system.mods import load_mod_catalog_block
                mod_catalog = load_mod_catalog_block()
                prompts = [*request_snapshot.system_prompts, *([mod_catalog] if mod_catalog else [])]
                from entity.constant.session_goals import GOAL_STATE_TEMPLATE
                from system.templates import read_template
                snapshot = self._loop.loop.app.get_system(ISessionManager).goals.prompt_snapshot(
                    self._loop.loop.session_id, self.character_name,
                )
                goal_block = build_goal_state_block(snapshot)
                prompts.append(
                    read_template(GOAL_STATE_TEMPLATE).replace("{{state}}", goal_block)
                    if snapshot.can_manage else goal_block
                )
                full_messages = [
                    CharacterSystemMessage(role=Role.SYSTEM, character_name=self.character_name, content=prompt)
                    for prompt in prompts
                ] + self._loop.loop.history.get_messages(current_character_agent=self.character_name)
                context = ToolContext(
                    loop=self._loop.loop,
                    session_id=self._loop.loop.session_id,
                    round_id=self._round_id,
                    character_name=self.character_name,
                    llm_profile=request_profile,
                )
                request = await prepare_main_multimodal_request(
                    full_messages, context, last_user_message=None,
                )
            except Exception as exc:
                if requires_lifecycle_propagation(exc):
                    raise
                logger.exception(
                    "Multimodal preprocessing failed | session=%s character=%s",
                    self._loop.loop.session_id, self.character_name,
                )
                return await self._error_result(
                    f"Multimodal preprocessing failed: {exc}",
                    stream_id=stream_id,
                    started_at=stream_started_at,
                    collected_metrics=self._collected_metrics,
                )

            async def _mark_streaming(started_stream_id: str) -> None:
                self._loop.loop.set_main_session_activity_phase(
                    self._activity_id,
                    MainSessionActivityPhase.streaming,
                    stream_id=started_stream_id,
                    character_name=self.character_name,
                )

            try:
                request_requires_tool = first_request_pending
                first_request_pending = False
                resp = await self._stream_consumer.consume(
                    self._loop.loop.session_id,
                    request.messages,
                    self._tools,
                    stream_id,
                    character_name=self.character_name,
                    llm=client,
                    on_first_chunk=_mark_streaming,
                    require_tool_call=request_requires_tool,
                )
            except asyncio.CancelledError:
                # 强制中断：固化当前参与Agent已显示的部分内容，然后上抛，
                # 由 MultiAgentLoop._cascade 停止级联
                partial = self._stream_consumer.partial_result(finish_reason="cancelled")
                partial_content = partial.content if partial else ""
                partial_metrics = partial.metrics if partial else None
                await self._emit_stream_done(
                    self._loop.loop.session_id,
                    stream_id,
                    "cancelled",
                    content=partial_content,
                    metrics=partial_metrics,
                    started_at=stream_started_at,
                )
                raise
            except Exception as exc:
                if requires_lifecycle_propagation(exc):
                    raise
                logger.exception(
                    "LLM error for agent=%s: %s",
                    self.character_name, exc,
                )
                return await self._error_result(
                    f"LLM error: {exc}",
                    stream_id=stream_id,
                    started_at=stream_started_at,
                    collected_metrics=self._collected_metrics,
                )

            self._loop.loop.record_request_usage(
                session_id=self._loop.loop.session_id, character_name=self.character_name,
                usage=resp.usage, profile=request_profile,
            )
            self._total_token_usage += resp.usage.total_tokens
            self._last_prompt_tokens = resp.usage.prompt_tokens
            await self._loop.loop._push_usage_update(self._loop.loop.session_id)

            # 发送 stream_done，固化本轮自然语言文本到前端
            await self._emit_stream_done(
                self._loop.loop.session_id,
                stream_id,
                resp.finish_reason,
                content=resp.content or "",
                metrics=resp.metrics,
                started_at=stream_started_at,
            )

            # ── 超限检测 ──
            # 每次LLM响应后检查，与普通模式主会话一致
            if self._last_prompt_tokens > 0 and request_profile.max_context_tokens > 0:
                max_output = request_profile.max_output_tokens if request_profile.max_output_tokens > 0 else 4096
                if (self._last_prompt_tokens + max_output + 5000) > request_profile.max_context_tokens:
                    logger.warning(
                        "Context over limit | session=%s character=%s turn=%d "
                        "prompt_tokens=%d max_context=%d",
                        self._loop.loop.session_id, self.character_name, turn,
                        self._last_prompt_tokens, request_profile.max_context_tokens,
                    )
                    return WorkerResult(
                        character_name=self.character_name,
                        parsed_json=AgentResponse(
                            content=f"[{self.character_name} 上下文超限，会话将被旋转]",
                        ),
                        raw_json="",
                        stream_buffer=[],
                        stream_id=stream_id,
                        total_token_usage=self._total_token_usage,
                        last_prompt_tokens=self._last_prompt_tokens,
                        reasoning=resp.reasoning_content,
                        context_over_limit=True,
                        collected_metrics=self._collected_metrics,
                        last_metrics=resp.metrics,
                    )

            # 有 tool_calls → 写入共享 History → 发送标准事件 → 执行工具 → 继续循环
            if resp.tool_calls:
                from entry.tool_execution import accept_tool_batch
                resp = await accept_tool_batch(
                    resp, self._loop.loop.app.get_system(IToolRegistry), self._sink,
                    self._loop.loop.session_id, stream_id,
                )
                self._loop.loop.set_main_session_activity_phase(
                    self._activity_id,
                    MainSessionActivityPhase.waiting_tool,
                    stream_id=None,
                    character_name=self.character_name,
                )
                # 1. 构造 History 格式的 ToolCall 列表
                history_tool_calls: list[HistoryToolCall] = []
                for tc in resp.tool_calls:
                    args_str = json.dumps(tc.arguments, ensure_ascii=False)
                    history_tool_calls.append(HistoryToolCall(
                        id=tc.id,
                        type="function",
                        function=FunctionCall(name=tc.name, arguments=args_str),
                    ))

                # 2. 写入 assistant message（含 tool_calls）到共享 History，并追加到本地 LLM 上下文
                assistant_msg = CharacterConversationMessage(
                    role=Role.ASSISTANT,
                    character_name=self.character_name,
                    content=resp.content or "",
                    tool_calls=history_tool_calls,
                    visible_characters=[self.character_name],
                    reasoning=resp.reasoning_content,
                )
                msg_index = self._loop.loop.history.add_message(assistant_msg)
                self._loop.loop.save_history(self._loop.loop.session_id)
                tool_card_targets = {
                    tc.id: history_row_id(msg_index, SessionHistoryRowKind.tool_card, tool_index)
                    for tool_index, tc in enumerate(resp.tool_calls)
                }
                tool_links = [
                    HistoryRowLink(
                        live_id=tool_card_live_id(tc.id),
                        history_row_id=tool_card_targets[tc.id],
                    )
                    for tc in resp.tool_calls
                ]
                if has_visible_history_message_row(assistant_msg):
                    await emit_stream_history_link(
                        self._sink, self._loop.loop.session_id, stream_id, msg_index,
                        links=tool_links,
                    )
                else:
                    await emit_history_links(self._sink, self._loop.loop.session_id, links=tool_links)

                async def emit_tool_card_result_link(tool_msg: ToolResultMessage) -> None:
                    target = None
                    for current_index, message in enumerate(self._loop.loop.history.iter_messages()):
                        if isinstance(message, CharacterConversationMessage) and message.tool_calls:
                            for tool_index, call in enumerate(message.tool_calls):
                                if call.id == tool_msg.tool_call_id:
                                    target = history_row_id(current_index, SessionHistoryRowKind.tool_card, tool_index)
                    if target is None:
                        logger.warning(
                            "Missing tool card target | session=%s tool_call_id=%s",
                            self._loop.loop.session_id, tool_msg.tool_call_id,
                        )
                        return
                    await emit_history_links(
                        self._sink,
                        self._loop.loop.session_id,
                        links=[HistoryRowLink(
                            live_id=tool_card_live_id(tool_msg.tool_call_id),
                            history_row_id=target,
                        )],
                    )
                if resp.metrics:
                    self._collected_metrics.append((self._loop.loop.session_id, msg_index, resp.metrics))

                full_messages.append(assistant_msg)

                # 3. 执行工具，写入结果到 History
                #    tool_call/tool_result 前端事件由 ToolExecutor 内部统一发送，此处不再重复
                postprocessing = False
                committed_tool_ids: set[str] = set()
                stop_current_round = False
                try:
                    _executed_tool_results: list[PreparedToolResult] = []
                    for tc in resp.tool_calls:
                        prepared = await self._tool_executor.execute(
                            tc, self._loop.loop.session_id,
                            round_id=self._round_id,
                            character_name=self.character_name,
                            llm_profile=request_profile,
                            activity_id=self._activity_id,
                            input_sequences=self._input_sequences,
                            stream_id=stream_id,
                        )

                        # 先保存共享History及预订，再发送通知。
                        tool_msg = prepared.message
                        tool_result_index = self._loop.loop.store_tool_result(prepared)
                        committed_tool_ids.add(tc.id)
                        postprocessing = True
                        effect = await self._tool_executor.postprocessor.after_committed(prepared, self._sink)
                        postprocessing = False
                        if not effect.suppress_tool_result_event:
                            await emit_tool_card_result_link(tool_msg)

                        full_messages.append(tool_msg)
                        _executed_tool_results.append(prepared)
                        if effect.stop_current_round or effect.loop_replaced:
                            self._loop.loop.complete_unexecuted_tool_calls(
                                resp.tool_calls, committed_tool_ids, self.character_name, "postprocess",
                            )
                            if effect.completion_message:
                                self._loop.loop.append_assistant_text(effect.completion_message)
                                await self._sink.emit_assistant_message(
                                    self._loop.loop.session_id, effect.completion_message, self.character_name,
                                )
                            stop_current_round = True
                            break

                    # 延迟注入 follow_up 消息
                    for tool_result in _executed_tool_results:
                        for fu_msg in tool_result.follow_up_messages:
                            self._loop.loop.history.add_message(fu_msg)
                            self._loop.loop.save_history(self._loop.loop.session_id)
                            full_messages.append(fu_msg)
                        tool_result.follow_up_messages.clear()
                except asyncio.CancelledError:
                    # 强制取消仍需补齐共享 History 中未执行的已接受调用。
                    _assistant_ids = {t.id for t in resp.tool_calls}
                    _executed_ids = committed_tool_ids | {
                        m.tool_call_id
                        for m in self._loop.loop.history.iter_messages()
                        if isinstance(m, ToolResultMessage) and m.tool_call_id in _assistant_ids
                    }
                    for tc in resp.tool_calls:
                        if tc.id in _executed_ids:
                            continue
                        tool_msg = _interrupted_result(
                            tc, self.character_name, "forced",
                        )
                        tool_result_index = self._loop.loop.history.add_message(tool_msg)
                        self._loop.loop.save_history(self._loop.loop.session_id)
                        await emit_tool_card_result_link(tool_msg)
                    raise
                except Exception as error:
                    if postprocessing or requires_lifecycle_propagation(error):
                        raise
                    # 普通异常补齐未执行的 tool_calls 后返回既有降级结果。
                    logger.exception(
                        "Worker tool loop failed | session=%s character=%s turn=%d",
                        self._loop.loop.session_id, self.character_name, turn,
                    )
                    _assistant_ids = {t.id for t in resp.tool_calls}
                    _executed_ids = {
                        m.tool_call_id
                        for m in self._loop.loop.history.iter_messages()
                        if isinstance(m, ToolResultMessage) and m.tool_call_id in _assistant_ids
                    }
                    for tc in resp.tool_calls:
                        if tc.id in _executed_ids:
                            continue
                        tool_msg = _interrupted_result(
                            tc, self.character_name, "unexpected",
                        )
                        tool_result_index = self._loop.loop.history.add_message(tool_msg)
                        self._loop.loop.save_history(self._loop.loop.session_id)
                        await emit_tool_card_result_link(tool_msg)
                    return WorkerResult(
                        character_name=self.character_name,
                        parsed_json=AgentResponse(content=""),
                        raw_json="",
                        stream_buffer=[],
                        stream_id=stream_id,
                        total_token_usage=self._total_token_usage,
                        last_prompt_tokens=self._last_prompt_tokens,
                        reasoning=resp.reasoning_content,
                        collected_metrics=self._collected_metrics,
                        last_metrics=resp.metrics,
                    )
                # 立即停止 worker，不再进入下一轮 LLM 调用
                if stop_current_round or self._loop.loop.is_interrupted():
                    logger.info(
                        "Worker interrupted after tool execution | session=%s character=%s turn=%d",
                        self._loop.loop.session_id, self.character_name, turn,
                    )
                    return WorkerResult(
                        stop_cascade=True,
                        character_name=self.character_name,
                        parsed_json=AgentResponse(content=""),
                        raw_json="",
                        stream_buffer=[],
                        stream_id=stream_id,
                        total_token_usage=self._total_token_usage,
                        last_prompt_tokens=self._last_prompt_tokens,
                        reasoning=resp.reasoning_content,
                        collected_metrics=self._collected_metrics,
                        last_metrics=resp.metrics,
                    )

                self._turn_counter.value += 1
                continue

            # 纯文本响应 → 解析 DSL 标签
            text = resp.content or ""
            preview = text[:LOG_PREVIEW_CHARS] + "..." if len(text) > LOG_PREVIEW_CHARS else text
            logger.info(
                "MultiAgentWorker raw text | session=%s character=%s turn=%d text_len=%d text=%r",
                self._loop.loop.session_id, self.character_name, turn, len(text), preview,
            )

            if not text or not text.strip():
                return await self._error_result(
                    "Empty response",
                    raw_text=text,
                    reasoning=resp.reasoning_content,
                    started_at=stream_started_at,
                    collected_metrics=self._collected_metrics,
                )

            parsed = self._parse_routing_tags(text)
            parsed.reasoning = resp.reasoning_content
            logger.info(
                "MultiAgentWorker DSL parse | session=%s character=%s turn=%d parsed=%s",
                self._loop.loop.session_id, self.character_name, turn, parsed,
            )

            return WorkerResult(
                character_name=self.character_name,
                parsed_json=parsed,
                raw_json=text,
                stream_buffer=[],
                stream_id=stream_id,
                total_token_usage=self._total_token_usage,
                last_prompt_tokens=self._last_prompt_tokens,
                reasoning=resp.reasoning_content,
                collected_metrics=self._collected_metrics,
                last_metrics=resp.metrics,
            )

        # tool loop 超过最大轮数
        return await self._error_result(
            f"Max tool turns ({max_tool_turns}) exceeded",
            stream_id=stream_id,
            started_at=stream_started_at,
            collected_metrics=self._collected_metrics,
        )

    # -- 辅助方法 ---------------------------------------------------------

    async def _error_result(
        self,
        error: str,
        raw_text: str = "",
        reasoning: str | None = None,
        stream_id: str = "",
        started_at: float | None = None,
        collected_metrics: list[tuple[str, int, MessageMetrics]] | None = None
        ) -> WorkerResult:
        """构造错误占位结果，同时推送错误文本到前端。"""
        had_goal = self._loop.loop.app.get_system(ISessionManager).goals.is_running(self._loop.loop.session_id)
        if had_goal and not self._loop.loop.is_interrupted():
            self._loop.loop.fail_active_goal(error)
        text = f"[{self.character_name} 响应失败: {error}]"
        stream_id = stream_id or f"multi_{self.character_name}_{uuid.uuid4().hex[:8]}_error"
        self._loop.loop.set_main_session_activity_phase(
            self._activity_id,
            MainSessionActivityPhase.streaming,
            stream_id=stream_id,
            character_name=self.character_name,
        )
        await self._emit_text(text, stream_id=stream_id, started_at=started_at)
        if had_goal:
            self._loop.loop.append_system_status(text, session_id=self._loop.loop.session_id)
        return WorkerResult(
            stop_cascade=had_goal,
            character_name=self.character_name,
            parsed_json=AgentResponse(
                content=text,
                visible_characters=[],
                response_characters=[],
                reasoning=reasoning,
            ),
            raw_json=raw_text,
            stream_id=stream_id,
            total_token_usage=self._total_token_usage,
            last_prompt_tokens=self._last_prompt_tokens,
            reasoning=reasoning,
            collected_metrics=collected_metrics or self._collected_metrics,
        )

    async def _emit_text(
        self,
        text: str,
        stream_id: str = "",
        started_at: float | None = None,
        ) -> None:
        """将一段文本以流式方式推送到前端（stream_delta + stream_done）。

        错误兜底推送，独立于桥接层主路径；正常流式路径统一走 StreamConsumer。
        仅在流式消费器未主动推送 content 的前提下使用，用于错误兜底文本展示。
        """
        stream_id = stream_id or f"multi_{self.character_name}_{uuid.uuid4().hex[:8]}"
        if text:
            await self._sink.emit_stream_delta(
                self._loop.loop.session_id,
                stream_id,
                delta=text,
                character_name=self.character_name,
            )
        await self._emit_stream_done(
            self._loop.loop.session_id,
            stream_id,
            "error",
            content=text,
            started_at=started_at or time.monotonic(),
        )

