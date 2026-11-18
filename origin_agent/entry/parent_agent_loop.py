"""ParentAgentLoop — 主 Agent 循环，继承 BasePrivateChatAgentLoop。

实现流式 LLM 调用、Memory 管理、session 旋转/归档、
工具审批流程和前端事件推送。每个 session 对应一个实例。

高层编排保留于此；具体职责委托给：
  - LoopSessionManager（session 生命周期）
  - ToolExecutor（工具审批/分发/事件）
  - StreamConsumer（LLM 流消费）
"""
# TODO: 大量在Messages格式化解构中没有对齐类型的问题
from __future__ import annotations

from interface.agentspace_service import IAgentspaceService
from interface.llm_profile_store import ILLMProfileStore
from interface.modality_capability_system import IModalityCapabilitySystem
from interface.runtime_system import IRuntimeSystem
from interface.session_manager import ISessionManager
from interface.sandbox import ISandbox
from interface.session_metadata_service import ISessionMetadataService
from interface.shell_manager import IShellManager
from interface.tool_registry import IToolRegistry

import asyncio
import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, TYPE_CHECKING

from system.llm_clients import LLMClientScope
from entity.puretype import (
    InputDelivery, LoopContinuationState, SessionStatus,
    LLMResponse, ToolCallRequest, Role, Loop, ToolAvailability,
    MessageContent, LLMProfile, MessageMetrics, QueuedMessage, HistoryRowLink,
    MainAgentIdentity, MainAgentRequestSnapshot,
    SessionHistoryRowKind, MainSessionActivitySource, MainSessionActivityPhase,
    ActivityEventKind, ActivityEventPhase, ActivityEventStatus,
    ContextLimitMode,
)
from entity.gentype import RefWrapper
from system.session_store import SessionStore
from entity.constant import (
    ApplicationState,
    InputDeliveryState,
    LOG_PREVIEW_CHARS,
    USER_CHARACTER_NAME,
)
from entity.messages import (
    History,
    BaseMessage,
    CharacterConversationMessage,
    FunctionCall,
    AudioBlock,
    ImageBlock,
    TextBlock,
    MessageBlock,
    ToolResultMessage,
    ToolCall as HistoryToolCall,
)
from entry.base_agent_loop import BasePrivateChatAgentLoop, IMainSessionLoop, ToolContext
from interface.agent_sink import IAgentSink
from entry.agent_support.messages import (
    build_agent_system_prompt,
    build_full_history_messages,
)
from system.prompt import build_dynamic_sandbox_spaces_block
from entity.error import IncompatibleHistoryError, ModalityForwardUnavailableError, SessionMetadataError
from entry.agent_support.multimodal import (
    blocks_from_dicts,
    content_to_text,
    summarize_message_for_log,
    prepare_main_multimodal_request,
    PreparedMultimodalRequest,
)
from entry.session_manager import LoopSessionManager
from entry.tool_executor import ToolExecutor, _interrupted_result
from entity.error import ApplicationStoppingError, LifecycleFailure
from system.lifecycle import requires_lifecycle_propagation
from entry.stream_consumer import StreamConsumer
from entry.history_projection import history_row_id, has_visible_history_message_row
from entry.stream_history_link import emit_history_links, emit_stream_history_link, tool_card_live_id
from system.templates import read_template
from entry.session_message_queue import SessionMessageQueue, activity_source_for_items
from entry.input_routing import dynamic_endpoint_target
from entry.context_compression import compress_main_session_history

if TYPE_CHECKING:
    from system.application import Application
    from system.context import RuntimeContext
    from entry.tool_post_dispatch import PreparedToolResult, ToolInputInjector

logger = logging.getLogger(__name__)


class ParentAgentLoop(BasePrivateChatAgentLoop, IMainSessionLoop):
    """主 Agent 循环 — 每个 WebSocket session 一个实例。

    继承 BasePrivateChatAgentLoop，实现：
    - 流式 LLM（委托给 StreamConsumer）
    - Memory 预取与同步
    - 上下文超限时的 session 旋转/归档（委托给 LoopSessionManager）
    - 工具审批流程（委托给 ToolExecutor）
    - 前端事件推送（通过 FrontendSink）
    """

    def __init__(
        self,
        app: Application,
        session_id: str,
        frontend_sink: IAgentSink,
        history_store_dir: Path | None = None,
        main_identity: MainAgentIdentity | None = None,
        ) -> None:
        super().__init__(app, session_id)
        self._frontend_sink: IAgentSink = frontend_sink

        self._session_store = (
            SessionStore(history_store_dir)
            if history_store_dir else None
        )

        # -- 从会话级/全局名称指针恢复根对象中的 LLM Profile --
        from system.session_profile_selection import resolve_saved_session_profile

        if self._session_store is not None:
            self._active_llm_profile = resolve_saved_session_profile(
                self._session_store, session_id, app.get_system(ILLMProfileStore),
            )

        self._init_main_agent_identity(self.active_llm_profile, identity=main_identity)

        # -- 生命周期管理（委托给 LoopSessionManager） --
        self._lifecycle: LoopSessionManager = LoopSessionManager(
            loop=self, history_store_dir=history_store_dir,
        )
        self._lifecycle.initialize()

        # -- 恢复会话级已加载工具集 --
        self._restore_loaded_toolsets()

        # -- 工具执行器 --
        self._tool_executor: ToolExecutor = ToolExecutor(loop=self)

        # -- LLM 流消费器 --
        self._stream_consumer: StreamConsumer = StreamConsumer(
            sink=self._frontend_sink,
            cancel_event=self._cancel_event,
        )

        # -- 主会话活动任务注册表（强制中断基础，IMainSessionLoop 公共实现）--
        self._init_round_registry()

        # SP-4: 会话级消息队列（_process_lock 已上移至 BaseAgentLoop.__init__）
        self._message_queue = SessionMessageQueue(self)

        # -- 处理状态 --
        # NOTE: _processing 已上移至 BaseAgentLoop.__init__，is_processing() 由基类提供
        self._event_loop: asyncio.AbstractEventLoop | None = None

        # 子Agent编排器由Application的SubAgentOrchestrator System持有。

    # ========================================================================
    # 抽象方法实现
    # ========================================================================

    @property
    def current_character_agent(self) -> str:
        return self.main_agent_identity.character_name

    @property
    def user_character_name(self) -> str:
        return USER_CHARACTER_NAME

    def _get_context(self) -> RuntimeContext:
        return self.app.get_system(IRuntimeSystem).context

    def get_sink(self) -> IAgentSink:
        return self._frontend_sink

    def _get_tool_definitions(self) -> list[dict]:
        """返回主 Agent 可用的工具 schema（已加载工具集 × MAIN scope）。"""
        definitions: list[dict] = self._get_effective_tool_definitions()
        return definitions if definitions else []

    async def _on_context_over_limit(self) -> None:
        """Handle a confirmed context limit using the current session setting."""
        new_sid = await self._handle_context_limit(self.session_id)
        if new_sid is not None:
            self.session_id = new_sid

    def _build_system_prompt(self, *, profile: LLMProfile | None) -> list[str]:
        prompts = build_agent_system_prompt(
            self.app.get_system(IRuntimeSystem).context,
            self._collect_skill_prompts(),
            profile=profile,
            session_id=self.session_id,
            loaded_toolsets=self._loaded_toolsets,
            main_identity=self.main_agent_identity,
        )
        dynamic_spaces_block = build_dynamic_sandbox_spaces_block(self.app.get_system(ISandbox))
        if dynamic_spaces_block:
            prompts.append(dynamic_spaces_block)
        from system.mods import load_mod_catalog_block
        mod_catalog = load_mod_catalog_block()
        if mod_catalog:
            prompts.append(mod_catalog)
        prompts.extend(self._collect_hook_system_prompts())
        from system.session_goals.prompt import build_goal_state_block
        from entity.constant.session_goals import GOAL_STATE_TEMPLATE
        snapshot = self.app.get_system(ISessionManager).goals.prompt_snapshot(self.session_id, self.current_character_agent)
        prompts.append(read_template(GOAL_STATE_TEMPLATE).replace("{{state}}", build_goal_state_block(snapshot)))
        return prompts

    @property
    def loop_type(self) -> Loop:
        """Return the actual ordinary main-session Loop type."""
        return Loop.parent

    @property
    def primary_agent_name(self) -> str:
        return self.current_character_agent

    def is_primary_agent(self, character_name: str) -> bool:
        return character_name == self.primary_agent_name

    def get_tool_availability_scope(self) -> ToolAvailability:
        return ToolAvailability.MAIN

    # -- 超限检查步骤（可被子类覆写）-------------------------------------------

    def _get_context_limit_mode(self) -> ContextLimitMode:
        return self.app.get_system(ISessionManager).get_context_limit_state(self.session_id).mode

    async def _handle_context_limit(
        self, sid: str, *, move_last_user_message: bool = False,
    ) -> str | None:
        """Fix the selected action before its first asynchronous operation."""
        mode = self._get_context_limit_mode()
        if mode is ContextLimitMode.COMPRESS:
            return sid if await compress_main_session_history(self, session_id=sid) else None
        try:
            return await self._lifecycle.rotate_session_for_continuation(
                sid, move_last_user_message=move_last_user_message,
            )
        except SessionMetadataError as error:
            await self.report_context_limit_rotation_blocked(sid, error)
            return None

    async def _check_over_limit_before_process(
        self,
        sid: str,
        move_last_user_message: bool
        ) -> str | None:
        """入口超限检查；元数据失败时报告并返回 None 终止本轮。"""
        if not self._lifecycle.is_context_over_limit(self.capture_active_llm_profile()):
            return sid
        return await self._handle_context_limit(sid, move_last_user_message=move_last_user_message)

    async def _check_over_limit_in_tool_loop(self, sid: str, *, profile: LLMProfile) -> str | None:
        """工具循环超限检查；元数据失败时报告并返回 None 终止循环。"""
        if not self._lifecycle.is_context_over_limit(profile):
            return sid
        new_sid = await self._handle_context_limit(sid)
        if new_sid is not None:
            self.session_id = new_sid
        return new_sid

    async def _check_over_limit_after_response(self, sid: str, *, profile: LLMProfile) -> None:
        """Compress completed text when selected; rotation keeps its existing timing."""
        if self._get_context_limit_mode() is ContextLimitMode.COMPRESS and self._lifecycle.is_context_over_limit(profile):
            await self._handle_context_limit(sid)

    # ========================================================================
    # 公共 API
    # ========================================================================

    def pop_session_rotated(self) -> str | None:
        return self._lifecycle.pop_session_rotated()

    def get_all_tool_stats(self) -> dict[str, dict[str, int]]:
        return self._tool_executor.get_tool_stats()

    def interrupt(self) -> None:
        super().interrupt()

    # ========================================================================
    # process_message — 主入口
    # ========================================================================

    async def process_message(
        self,
        user_message: MessageContent,
        *,
        skip_append: bool = False,
        character_name: str = USER_CHARACTER_NAME,
        activity_source: MainSessionActivitySource = MainSessionActivitySource.other,
        activity_id: str | None = None,
        require_tool_call: bool = False,
        input_sequences: list[int] | None = None,
        **kwargs
        ) -> str:
        sid = self.session_id
        self._cancel_event.clear()
        self._disgust_event.clear()
        self._event_loop = asyncio.get_running_loop()
        owns_activity = activity_id is None
        active_id = activity_id or self.ensure_main_session_activity(
            activity_source,
            character_name=self.current_character_agent,
        )
        input_sequences = list(input_sequences or [])


        try:
            # 无 LLM client 时返回错误（不进工具循环）
            if self.active_llm_profile is None:
                logger.warning("No LLM client available | session=%s", sid)
                err_text = "尚未配置 LLM 模型。请在前端「模型配置」中新建或选择一个配置后重试。"
                # NOTE: 错误文本以系统状态消息显示（对 LLM 不可见），持久化进历史。
                self.fail_active_goal(err_text)
                self.append_system_status(err_text, session_id=sid)
                return err_text

            logger.info(
                "Received user message | session=%s content=%s",
                sid, summarize_message_for_log(user_message),
            )
            async with self.reply_scope():
                current_task = asyncio.current_task()
                self.register_round_task(current_task)
                self._processing = True
                self.set_main_session_activity_phase(
                    active_id,
                    MainSessionActivityPhase.preparing,
                    character_name=self.current_character_agent,
                )
                try:
                    initial_request = self.prepare_main_agent_request()
                    await self.publish_main_agent_identity()
                    if not skip_append:
                        await self.append_user_message(user_message, character_name=character_name)

                    # 历史过长时自动终结会话
                    rotated_sid = await self._check_over_limit_before_process(
                        sid,
                        move_last_user_message=True,
                    )
                    if rotated_sid is None:
                        return ""
                    sid = rotated_sid
                    self.session_id = sid

                    reply = await self._run_tool_loop(
                        sid, activity_id=active_id,
                        input_sequences=input_sequences,
                        require_tool_call=require_tool_call,
                        initial_request=initial_request,
                    )
                    logger.info("Reply sent | session=%s reply=%s", sid, summarize_message_for_log(reply))
                    return reply
                finally:
                    self._processing = False
                    self._cancel_event.clear()
                    self.unregister_round_task(current_task)
        finally:
            if owns_activity:
                self.finish_main_session_activity(active_id)

    async def resume(self) -> str:
        """从当前历史状态恢复工具链执行。

        清除中断/厌恶标志，重置工具调用计数器（_run_tool_loop 内部自动重置），
        从当前历史构建 messages 并重新进入工具循环。
        不追加任何 user 消息。SystemStatusMessage 对 LLM 不可见，自动被过滤。
        返回助手回复文本（空串表示无回复）。
        """
        return await self._resume_from_history()

    async def run_loop_continuation(self, state: LoopContinuationState) -> None:
        await self._resume_from_history(continuation=state)

    async def _resume_from_history(
        self, *, continuation: LoopContinuationState | None = None,
    ) -> str:
        if continuation is not None and continuation.phase == "cancelled":
            return ""
        sid = self.session_id
        if continuation is None:
            self._cancel_event.clear()
            self._disgust_event.clear()
        self._event_loop = asyncio.get_running_loop()
        activity_id = (
            continuation.activity_id if continuation is not None
            else self.ensure_main_session_activity(
                MainSessionActivitySource.resume,
                character_name=self.current_character_agent,
            )
        )

        try:
            if continuation is None and self.active_llm_profile is None:
                err_text = "尚未配置 LLM 模型。请在前端「模型配置」中新建或选择一个配置后重试。"
                self.fail_active_goal(err_text)
                self.append_system_status(err_text, session_id=sid)
                return err_text

            async with self.reply_scope():
                if continuation is not None:
                    manager = self.app.get_system(ISessionManager)
                    info = manager.get(sid)
                    if (continuation.phase == "cancelled" or not self.is_current_session_loop()
                            or info is None or info.status is SessionStatus.archived
                            or manager.is_session_deleting(sid)):
                        return ""
                current_task = asyncio.current_task()
                self.register_round_task(current_task)
                try:
                    if continuation is not None:
                        if not self._message_queue.claim_loop_continuation(continuation):
                            return ""
                        self._cancel_event.clear()
                        self._disgust_event.clear()
                    self._processing = True
                    self.set_main_session_activity_phase(
                        activity_id,
                        MainSessionActivityPhase.preparing,
                        character_name=self.current_character_agent,
                    )
                    if self.active_llm_profile is None:
                        err_text = "No LLM Profile is selected."
                        self.fail_active_goal(err_text)
                        await self._emit_persisted_system_status(sid, err_text)
                        return err_text
                    initial_request = self.prepare_main_agent_request()
                    await self.publish_main_agent_identity()
                    rotated_sid = await self._check_over_limit_before_process(
                        sid,
                        move_last_user_message=False,
                    )
                    if rotated_sid is None:
                        return ""
                    sid = rotated_sid
                    self.session_id = sid

                    reply = await self._run_tool_loop(
                        sid, activity_id=activity_id,
                        input_sequences=[],
                        initial_request=initial_request,
                    )
                    if reply:
                        reply_character = self.current_character_agent
                        await self._frontend_sink.emit_assistant_message(
                            sid, reply, reply_character,
                        )
                    return reply
                finally:
                    self._processing = False
                    self._cancel_event.clear()
                    self.unregister_round_task(current_task)
        finally:
            if continuation is None:
                self.finish_main_session_activity(activity_id)

    def _commit_tool_follow_up_messages(
        self, prepared_results: list[PreparedToolResult], *, session_id: str,
    ) -> None:
        """Commit executed-prefix follow-ups once, removing each only after strict save."""
        for prepared in prepared_results:
            while prepared.follow_up_messages:
                message = prepared.follow_up_messages[0]
                self._history.add_message(message)
                self.save_history(session_id)
                del prepared.follow_up_messages[0]

    async def _run_tool_loop(
        self,
        sid: str,
        *,
        activity_id: str,
        input_sequences: list[int] | None = None,
        require_tool_call: bool = False,
        initial_request: MainAgentRequestSnapshot | None = None,
        ) -> str:
        """执行 LLM 工具调用循环。"""
        limit_template = read_template("messages/tool_turn_limit.txt")
        if not limit_template or limit_template.count("{{MAX_TOOL_TURNS}}") != 1:
            raise ValueError("Invalid or missing messages/tool_turn_limit.txt template")
        first_request_pending = require_tool_call
        request_character_name = self.current_character_agent
        round_id: str | None = None

        turn: RefWrapper[int] = RefWrapper(value=0)
        self._tool_executor.set_turn_counter(turn)

        # 预初始化：有效上限始终为正整数，但动态边界也可能直接结束已有计数。
        # 循环退出后的超限路径仍需引用最后一个流的状态。
        stream_id: str = ""
        stream_started_at: float = time.monotonic()

        scope = LLMClientScope(self.app.get_system(IRuntimeSystem), owner=f"main:{sid}")
        primary_error: BaseException | None = None
        try:
            while True:
                max_tool_turns = self.max_tool_turns
                if self.is_tool_turn_limit_reached(turn.value):
                    break
                if self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING:
                    return ""
                if self._cancel_event.is_set():
                    # 取消事件检查点：只写一次系统状态并结束当前工具循环。
                    self.append_system_status("已中断", session_id=sid)
                    return ""
                request_snapshot = initial_request or self.prepare_main_agent_request()
                initial_request = None
                next_character_name = request_snapshot.identity.character_name
                if next_character_name != request_character_name and round_id is not None:
                    self.end_agentspace_round(request_character_name, round_id)
                    round_id = None
                request_character_name = next_character_name
                if round_id is None:
                    round_id = self.begin_agentspace_round(request_character_name)
                await self.publish_main_agent_identity()
                await self.prepare_mod_context()
                turn.value += 1

                # 多模态块预检：检测 messages 中的 ImageBlock/AudioBlock，
                # 自动探查能力，不支持时转发借用并替换为描述文本。
                # 无法转发（无引用 Profile）→ 终止本轮并持久化配置指引供前端展示；
                # 探针/转发途中的 provider 错误 → 降级为用户可见错误，不穿透炸轮次。
                stream_id = uuid.uuid4().hex[:12]
                stream_started_at = time.monotonic()
                self.record_activity_event(
                    ActivityEventKind.agent_response,
                    ActivityEventPhase.started,
                    ActivityEventStatus.active,
                    activity_id=activity_id,
                    input_sequences=input_sequences,
                    stream_id=stream_id,
                    character_name=request_character_name,
                )
                try:
                    request_profile = request_snapshot.llm_profile
                    if request_profile is None:
                        await self._emit_persisted_system_status(sid, "No LLM Profile is selected.")
                        return ""
                    client = scope.get_client(request_profile)
                    messages = self._get_full_history(sid, profile=request_profile)
                    request = await self._prepare_multimodal_request(
                        sid, messages, round_id, profile=request_profile,
                    )
                except ModalityForwardUnavailableError as exc:
                    logger.warning(
                        "Modality forward unavailable | session=%s error=%s", sid, exc,
                    )
                    await self._emit_persisted_system_status(sid, str(exc))
                    await self._emit_stream_done(
                        sid, stream_id, "error", content="", metrics=None,
                        activity_id=activity_id, input_sequences=input_sequences,
                        started_at=stream_started_at,
                    )
                    return ""
                except Exception as exc:
                    if requires_lifecycle_propagation(exc):
                        raise
                    logger.exception("Multimodal preprocessing failed for session=%s", sid)
                    err_text = (
                        f"Multimodal preprocessing failed, please try again later. "
                        f"Details: {exc}"
                    )
                    await self._emit_persisted_system_status(sid, err_text)
                    await self._emit_stream_done(
                        sid, stream_id, "error", content="", metrics=None,
                        activity_id=activity_id, input_sequences=input_sequences,
                        started_at=stream_started_at,
                    )
                    return ""

                self.set_main_session_activity_phase(
                    activity_id,
                    MainSessionActivityPhase.waiting_first_token,
                    stream_id=stream_id,
                    character_name=request_character_name,
                )

                async def _mark_streaming(started_stream_id: str) -> None:
                    self.set_main_session_activity_phase(
                        activity_id,
                        MainSessionActivityPhase.streaming,
                        stream_id=started_stream_id,
                        character_name=request_character_name,
                    )

                try:
                    request_requires_tool = first_request_pending
                    first_request_pending = False
                    resp, has_complete_usage = await self._stream_consumer.consume(
                        sid, request.messages,
                        self._get_tool_definitions(),
                        stream_id,
                        character_name=request_character_name,
                        llm=client,
                        last_user_message=request.last_user_message,
                        on_first_chunk=_mark_streaming,
                        require_tool_call=request_requires_tool,
                    )
                except asyncio.CancelledError:
                    # 强制中断收尾：保留已显示文字并补发 cancelled。
                    partial = self._stream_consumer.partial_result(finish_reason="cancelled")
                    partial_content = partial.content if partial else ""
                    partial_metrics = partial.metrics if partial else None
                    if partial_content:
                        msg_index = self._append(
                            sid, Role.ASSISTANT, partial_content,
                            character_name=request_character_name,
                            reasoning_content=partial.reasoning_content if partial else None,
                            display_stream_id=stream_id,
                        )
                        if partial_metrics and self._session_store is not None:
                            self._session_store.merge_message_metrics([(sid, msg_index, partial_metrics)])
                        self.append_system_status("已中断", session_id=sid)
                        await emit_stream_history_link(self._frontend_sink, sid, stream_id, msg_index)
                    else:
                        self.append_system_status("已中断", session_id=sid)
                    await self._emit_stream_done(
                        sid, stream_id, "cancelled",
                        content=partial_content, metrics=partial_metrics,
                        activity_id=activity_id, input_sequences=input_sequences,
                        started_at=stream_started_at,
                    )
                    return partial_content or ""
                except Exception as llm_exc:
                    if requires_lifecycle_propagation(llm_exc):
                        raise
                    logger.exception("LLM call failed for session=%s", sid)
                    # NOTE: D1——失败时保留 user 消息（不再移除），错误回复持久化为
                    # assistant 消息。前后端状态一致，重新生成自然命中刚失败的消息。
                    err_text = (
                        f"The service provider returned an error, please try again later. "
                        f"Details: {llm_exc}"
                    )
                    await self._emit_persisted_system_status(sid, err_text)
                    await self._emit_stream_done(
                        sid, stream_id, "error", content="", metrics=None,
                        activity_id=activity_id, input_sequences=input_sequences,
                        started_at=stream_started_at,
                    )
                    return ""
                if has_complete_usage:
                    self.record_request_usage(
                        session_id=sid, character_name=request_character_name,
                        usage=resp.usage, profile=request_profile,
                    )
                    await self._push_usage_update(sid)
                if self._cancel_event.is_set():
                    await self._emit_stream_done(
                        sid, stream_id, "cancelled",
                        content=resp.content or "", metrics=resp.metrics,
                        activity_id=activity_id, input_sequences=input_sequences,
                        started_at=stream_started_at,
                    )
                    if resp.content:
                        msg_index = self._append(
                            sid, Role.ASSISTANT, resp.content,
                            reasoning_content=resp.reasoning_content,
                            display_stream_id=stream_id,
                        )
                        if resp.metrics and self._session_store is not None:
                            self._session_store.merge_message_metrics([(sid, msg_index, resp.metrics)])
                        await emit_stream_history_link(self._frontend_sink, sid, stream_id, msg_index)
                        return resp.content
                    self.append_system_status("已中断", session_id=sid)
                    return ""

                if resp.tool_calls:
                    tool_names = ", ".join(tc.name for tc in resp.tool_calls)
                    logger.info(
                        "Agent response | session=%s tools=[%s] content=%s",
                        sid, tool_names,
                        (resp.content[:LOG_PREVIEW_CHARS] + "...")
                        if len(resp.content or "") > LOG_PREVIEW_CHARS
                        else (resp.content or ""),
                    )
                else:
                    logger.info(
                        "Agent response | session=%s content=%s",
                        sid,
                        (resp.content[:LOG_PREVIEW_CHARS] + "...")
                        if len(resp.content or "") > LOG_PREVIEW_CHARS
                        else (resp.content or ""),
                    )

                await self._emit_stream_done(
                    sid, stream_id, resp.finish_reason,
                    content=resp.content or "", metrics=resp.metrics,
                    activity_id=activity_id, input_sequences=input_sequences,
                    started_at=stream_started_at,
                )

                if not resp.tool_calls:
                    assistant_text = resp.content or ""
                    msg_index = self._append(
                        sid, Role.ASSISTANT, assistant_text,
                        character_name=request_character_name,
                        reasoning_content=resp.reasoning_content,
                        display_stream_id=stream_id if assistant_text or resp.reasoning_content else None,
                    )
                    if resp.metrics and self._session_store is not None:
                        self._session_store.merge_message_metrics([(sid, msg_index, resp.metrics)])
                    await emit_stream_history_link(self._frontend_sink, sid, stream_id, msg_index)
                    await self._check_over_limit_after_response(sid, profile=request_profile)
                    return assistant_text

                self.set_main_session_activity_phase(
                    activity_id,
                    MainSessionActivityPhase.waiting_tool,
                    stream_id=None,
                    character_name=request_character_name,
                )

                # 在 assistant History 提交前截断批次；丢弃项不进入审批或配对。
                from entry.tool_execution import accept_tool_batch
                resp = await accept_tool_batch(
                    resp, self.app.get_system(IToolRegistry), self._frontend_sink, sid, stream_id,
                )

                # 存储 assistant 消息（含已接受 tool_calls）
                msg_index = self._store_assistant_with_tools(sid, resp, display_stream_id=stream_id)
                if resp.metrics and self._session_store is not None:
                    self._session_store.merge_message_metrics([(sid, msg_index, resp.metrics)])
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
                if has_visible_history_message_row(
                    self._history.get_message(msg_index),
                ):
                    await emit_stream_history_link(
                        self._frontend_sink, sid, stream_id, msg_index, links=tool_links,
                    )
                else:
                    await emit_history_links(
                        self._frontend_sink, sid, links=tool_links,
                    )
                async def emit_tool_card_result_link(tool_msg: ToolResultMessage) -> None:
                    # after 可截断或替换更早History，不能重用调用前的整数索引。
                    target = None
                    for current_index, message in enumerate(self._history.iter_messages()):
                        if isinstance(message, CharacterConversationMessage) and message.tool_calls:
                            for tool_index, call in enumerate(message.tool_calls):
                                if call.id == tool_msg.tool_call_id:
                                    target = history_row_id(current_index, SessionHistoryRowKind.tool_card, tool_index)
                    if target is None:
                        logger.warning(
                            "Missing tool card target | session=%s tool_call_id=%s",
                            sid, tool_msg.tool_call_id,
                        )
                        return
                    await emit_history_links(
                        self._frontend_sink,
                        sid,
                        links=[HistoryRowLink(
                            live_id=tool_card_live_id(tool_msg.tool_call_id),
                            history_row_id=target,
                        )],
                    )
                # 委托给 ToolExecutor 执行工具调用
                postprocessing = False
                committed_tool_ids: set[str] = set()
                try:
                    _executed_tool_results: list[PreparedToolResult] = []
                    for tc in resp.tool_calls:
                        prepared = await self._tool_executor.execute(
                            tc, sid,
                            round_id=round_id,
                            character_name=request_character_name,
                            llm_profile=request_profile,
                            activity_id=activity_id,
                            input_sequences=input_sequences,
                            stream_id=stream_id,
                        )
                        tool_msg = prepared.message
                        tool_result_index = self.store_tool_result(prepared)
                        committed_tool_ids.add(tc.id)
                        messages.append(tool_msg)
                        postprocessing = True
                        effect = await self._tool_executor.postprocessor.after_committed(
                            prepared, self._frontend_sink,
                        )
                        postprocessing = False
                        if not effect.suppress_tool_result_event:
                            await emit_tool_card_result_link(tool_msg)
                        await self._push_usage_update(sid)
                        _executed_tool_results.append(prepared)

                        if effect.stop_current_round or effect.loop_replaced:
                            self.complete_unexecuted_tool_calls(
                                resp.tool_calls, committed_tool_ids,
                                request_character_name, "postprocess",
                            )
                            if effect.loop_replaced:
                                postprocessing = True
                                self._commit_tool_follow_up_messages(
                                    _executed_tool_results, session_id=sid,
                                )
                                postprocessing = False
                            if effect.completion_message:
                                self._append(sid, Role.ASSISTANT, effect.completion_message, character_name=request_character_name)
                            return effect.completion_message or ""


                    # 延迟注入 follow_up 消息（当前轮所有工具调用完成后）
                    self._commit_tool_follow_up_messages(_executed_tool_results, session_id=sid)
                except asyncio.CancelledError:
                    # 已被 after 压缩移除的结果也属于已提交，禁止重新补回。
                    _assistant_ids = {t.id for t in resp.tool_calls}
                    _executed_ids = committed_tool_ids | {
                        m.tool_call_id
                        for m in self._history.iter_messages()
                        if isinstance(m, ToolResultMessage) and m.tool_call_id in _assistant_ids
                    }
                    for tc in resp.tool_calls:
                        if tc.id in _executed_ids:
                            continue
                        tool_msg = _interrupted_result(
                            tc, request_character_name, "forced",
                        )
                        messages.append(tool_msg)
                        tool_result_index = self._history.add_message(tool_msg)
                        self.save_history(sid)
                        await emit_tool_card_result_link(tool_msg)
                    self.append_system_status("已中断", session_id=sid)
                    raise
                except Exception as error:
                    if postprocessing or requires_lifecycle_propagation(error):
                        raise
                    # 非取消异常同样补齐 tool_calls，再按既有错误路径降级。
                    logger.exception("Tool loop failed for session=%s", sid)
                    _assistant_ids = {t.id for t in resp.tool_calls}
                    _executed_ids = {
                        m.tool_call_id
                        for m in self._history.iter_messages()
                        if isinstance(m, ToolResultMessage) and m.tool_call_id in _assistant_ids
                    }
                    for tc in resp.tool_calls:
                        if tc.id in _executed_ids:
                            continue
                        tool_msg = _interrupted_result(
                            tc, request_character_name, "unexpected",
                        )
                        messages.append(tool_msg)
                        tool_result_index = self._history.add_message(tool_msg)
                        self.save_history(sid)
                        await emit_tool_card_result_link(tool_msg)
                    await self._emit_persisted_system_status(sid, "工具链异常中断")
                    await self._emit_stream_done(
                        sid, stream_id, "error", content="", metrics=None,
                        activity_id=activity_id, input_sequences=input_sequences,
                        started_at=stream_started_at,
                    )
                    return ""

                rotated_sid = await self._check_over_limit_in_tool_loop(sid, profile=request_profile)
                if rotated_sid is None:
                    return ""
                sid = rotated_sid

        except BaseException as error:
            primary_error = error
            raise
        finally:
            failures: list[BaseException] = []
            try:
                scope.close()
            except BaseException as error:
                failures.append(error)
            try:
                if round_id is not None:
                    self.end_agentspace_round(request_character_name, round_id)
            except BaseException as error:
                if all(error is not item for item in failures):
                    failures.append(error)
            if failures:
                if primary_error is not None and all(primary_error is not item for item in failures):
                    failures.insert(0, primary_error)
                if len(failures) == 1:
                    raise failures[0]
                raise BaseExceptionGroup("Main reply and cleanup failed", failures) from None

        logger.warning(
            "Tool-call loop exceeded max turns (%d) for session=%s",
            max_tool_turns, sid,
        )
        await self._emit_stream_done(
                        sid, stream_id, "error", content="", metrics=None,
                        activity_id=activity_id, input_sequences=input_sequences,
                        started_at=stream_started_at,
                    )
        status_text = limit_template.replace("{{MAX_TOOL_TURNS}}", str(max_tool_turns))
        status_index = self.append_system_status(status_text, session_id=sid)
        await self._frontend_sink.emit_system_message(
            sid,
            status_text,
            history_index=status_index,
            is_system_status=True,
        )
        return ""

    # ========================================================================
    # 主会话每请求准备：媒体开关、能力路由与最后用户消息引用快照。
    # ========================================================================

    async def _prepare_multimodal_request(
        self,
        sid: str,
        messages: list[BaseMessage],
        round_id: str,
        *,
        profile: LLMProfile
        ) -> PreparedMultimodalRequest:
        """请求视图不能覆盖原消息列表，重新开启才能恢复原媒体。"""
        context = ToolContext(
            loop=self,
            session_id=sid,
            round_id=round_id,
            character_name=self.current_character_agent,
            llm_profile=profile,
        )
        return await prepare_main_multimodal_request(
            messages, context, last_user_message=self._history.last_user_message,
        )

    # ========================================================================
    # 历史 / 消息构建
    # ========================================================================

    async def append_user_message(
        self,
        content: Any,
        *,
        display_content: Any | None = None,
        character_name: str = USER_CHARACTER_NAME,
        client_message_id: str | None = None,
        **kwargs: Any
        ) -> int:
        hooks_context, fixator_context = self._collect_hooks_context()

        dynamic_parts: list[str] = []
        if hooks_context:
            dynamic_parts.append(hooks_context)
        dynamic_suffix = "\n".join(dynamic_parts) if dynamic_parts else None

        index = self._append(
            self.session_id, Role.USER, content,
            character_name=character_name,
            message_suffix=fixator_context or None,
            dynamic_message_suffix=dynamic_suffix,
        )
        await self._frontend_sink.emit_user_message(
            self.session_id,
            display_content if display_content is not None else content,
            character_name, index,
            client_message_id=client_message_id,
            message_suffix=fixator_context or None,
            dynamic_message_suffix=dynamic_suffix,
        )
        return index

    # -- SP-4 会话消息队列接入 ------------------------------------------------

    def can_respond_as(self, character_name: str) -> bool:
        return character_name == self.current_character_agent

    def get_tool_input_injector(self, *, character_name: str) -> "ToolInputInjector | None":
        """Bind tool input delivery to the actual executing Agent."""
        return self._message_queue.new_tool_reservation(character_name=character_name)

    def build_queued_message(self, item: QueuedMessage) -> CharacterConversationMessage:
        content = blocks_from_dicts(item.content) if isinstance(item.content, list) else item.content
        target = dynamic_endpoint_target(item)
        hooks, fixator = self._collect_hooks_context() if item.source == "ws" else (None, None)
        return CharacterConversationMessage(
            role=Role.USER, character_name=item.character_name, content=content,
            visible_characters=[target] if target is not None else [self.current_character_agent],
            response_characters=[target] if target is not None else None,
            message_suffix=fixator or None, dynamic_message_suffix=hooks or None,
        )

    async def run_pending_round(self, *, reservation_id: str) -> bool:
        """Select a batch under the reply lock and report whether inputs were taken."""
        activity_id: str | None = None
        current_task = asyncio.current_task()
        registered = False
        reply: str | None = None
        items: list[InputDelivery[QueuedMessage]] = []
        notify_completed = False
        primary_error: BaseException | None = None
        try:
            async with self.reply_scope():
                items = self._message_queue.reserve_round_inputs(reservation_id=reservation_id)
                if not items:
                    return False
                require_tool_call = any(item.payload.require_tool_call for item in items)
                if require_tool_call and len(items) != 1:
                    raise LifecycleFailure("A required-tool input must occupy a single-message batch")
                target = dynamic_endpoint_target(items[0].payload)
                activity_id = self.ensure_main_session_activity(
                    activity_source_for_items([item.payload for item in items]),
                    character_name=self.current_character_agent,
                )
                input_sequences = [item.sequence for item in items]
                self.register_round_task(current_task)
                registered = True
                self._processing = True
                self.set_main_session_activity_phase(
                    activity_id,
                    MainSessionActivityPhase.preparing,
                    character_name=self.current_character_agent,
                )
                self._event_loop = asyncio.get_running_loop()
                try:
                    if self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING:
                        return True
                    sid = self.session_id
                    queue = self._message_queue
                    try:
                        checked_sid = await self._check_over_limit_before_process(
                            sid, move_last_user_message=False,
                        )
                    except asyncio.CancelledError as cancellation:
                        # 入轮摘要等待被取消时，先同步消费本批输入，防止队列自动重跑。
                        runtime = self.app.get_system(IRuntimeSystem)
                        if (runtime.state is ApplicationState.RUNNING
                                and self.session_id == sid and self.is_current_session_loop()):
                            try:
                                persisted = self._persist_input_deliveries(items)
                                await self._emit_persisted_input_deliveries(persisted)
                            except asyncio.CancelledError:
                                raise cancellation
                            except BaseException as handoff_error:
                                raise BaseExceptionGroup(
                                    "Input cancellation and persistence handoff failed",
                                    [cancellation, handoff_error],
                                ) from None
                        raise
                    context_ready = checked_sid is not None
                    if checked_sid is not None:
                        sid = checked_sid
                        self.session_id = sid
                    rotated: bool = queue.last_known_sid != sid
                    interrupted: bool = self._cancel_event.is_set()
                    self._cancel_event.clear()
                    self._disgust_event.clear()
                    goal_input_valid = self.prepare_goal_inputs(items) if context_ready else False
                    should_run = (
                        goal_input_valid and not rotated and not interrupted
                        and self.app.get_system(IRuntimeSystem).state is ApplicationState.RUNNING
                    )
                    # 取最后一条非 None 的 llm_profile_name；None 表示沿用当前配置。
                    selected_name = next(
                        (m.payload.llm_profile_name for m in reversed(items)
                         if m.payload.llm_profile_name is not None),
                        None,
                    )
                    selection_error: str | None = None
                    initial_request: MainAgentRequestSnapshot | None = None
                    if should_run and selected_name is not None:
                        try:
                            profile = self.app.get_system(ILLMProfileStore).resolve_profile_name(
                                selected_name,
                            )
                            self.set_profile(profile)
                        except (LookupError, ValueError) as exc:
                            selection_error = f"LLM Profile selection failed: {exc}"
                            logger.warning(
                                "Queued message Profile selection failed | "
                                "session=%s name=%r error=%s",
                                sid,
                                selected_name,
                                exc,
                            )
                            should_run = False
                    if should_run and self.active_llm_profile is None:
                        selection_error = "No LLM Profile is selected."
                        should_run = False
                    if should_run:
                        initial_request = self.prepare_main_agent_request()
                    await self._commit_input_deliveries(items)
                    if selection_error is not None:
                        self.fail_active_goal(selection_error)
                        await self._emit_persisted_system_status(sid, selection_error)
                    if context_ready and target is not None and not self.can_respond_as(target):
                        await self.report_unavailable_dynamic_target(target)
                        should_run = False
                    if should_run:
                        await self.publish_main_agent_identity()
                        reply = await self._run_tool_loop(
                            sid,
                            activity_id=activity_id,
                            input_sequences=input_sequences,
                            require_tool_call=require_tool_call,
                            initial_request=initial_request,
                        )
                    if reply:
                        reply_character = self.current_character_agent
                        await self._frontend_sink.emit_assistant_message(
                            sid, reply, reply_character,
                        )
                    queue.last_known_sid = self.session_id
                    notify_completed = True
                finally:
                    self._processing = False
                    self._cancel_event.clear()

            return True
        except BaseException as error:
            primary_error = error
            notify_completed = (
                isinstance(error, asyncio.CancelledError) and registered
                and all(item.state is InputDeliveryState.PERSISTED for item in items)
            )
            raise
        finally:
            failures: list[BaseException] = []
            if activity_id is not None:
                try:
                    self.finish_main_session_activity(activity_id)
                except BaseException as error:
                    failures.append(error)
            if registered:
                try:
                    self.unregister_round_task(current_task)
                except BaseException as error:
                    failures.append(error)
            if notify_completed and not failures:
                try:
                    if (self.app.get_system(IRuntimeSystem).state is ApplicationState.RUNNING
                            and self.is_current_session_loop()):
                        await self.notify_round_done()
                except asyncio.CancelledError as error:
                    if not isinstance(primary_error, asyncio.CancelledError):
                        failures.append(error)
                except BaseException as error:
                    failures.append(error)
            if failures:
                if primary_error is not None and all(primary_error is not item for item in failures):
                    failures.insert(0, primary_error)
                if len(failures) == 1:
                    raise failures[0]
                raise BaseExceptionGroup("Main input round and final notification failed", failures) from None

    def _append(
        self,
        session_id: str,
        role: Role,
        content: str | list[dict[str, Any]],
        reasoning_content: str | None = None,
        character_name: str | None = None,
        message_suffix: str | None = None,
        dynamic_message_suffix: str | None = None,
        *,
        display_stream_id: str | None = None,
        ) -> int:
        if character_name is None:
            character_name = (
                self.current_character_agent
                if role == Role.ASSISTANT
                else USER_CHARACTER_NAME
            )
        message_content: str | list[MessageBlock]
        if isinstance(content, str):
            message_content = content
        else:
            message_content = blocks_from_dicts(content)
        if isinstance(message_content, str):
            message = CharacterConversationMessage(
                role=role,
                character_name=character_name,
                content=message_content,
                visible_characters=(
                    [self.current_character_agent] if role == Role.USER else None
                ),
                reasoning=reasoning_content,
                message_suffix=message_suffix,
                dynamic_message_suffix=dynamic_message_suffix,
            )
        else:
            message = CharacterConversationMessage(
                role=role,
                character_name=character_name,
                content=message_content,
                visible_characters=(
                    [self.current_character_agent] if role == Role.USER else None
                ),
                reasoning=reasoning_content,
                message_suffix=message_suffix,
                dynamic_message_suffix=dynamic_message_suffix,
                tool_calls=None,
            )
        if display_stream_id is not None:
            message.bind_display_stream_id(display_stream_id)
        index = self._history.add_message(message)
        self.save_history(session_id)
        return index

    def _get_full_history(self, session_id: str, *, profile: LLMProfile | None) -> list[BaseMessage]:
        system_prompts = self._build_system_prompt(profile=profile)
        return build_full_history_messages(
            system_prompts, self._history, self.current_character_agent,
        )

    # ------------------------------------------------------------------
    # 公共生命周期/状态访问接口（供 LoopSessionManager 等外部调用）
    # ------------------------------------------------------------------

    @property
    def active_max_context_tokens(self) -> int:
        """返回活跃配置的上下文窗口大小。无 active profile 时用 LlmProfile 字段默认值。"""
        profile = self.capture_active_llm_profile()
        return (profile.max_context_tokens if profile else 0) or LLMProfile().max_context_tokens

    @property
    def active_max_output_tokens(self) -> int:
        """返回活跃配置的最大输出 token 数。无 active profile 时用 LlmProfile 字段默认值。"""
        profile = self.capture_active_llm_profile()
        return (profile.max_output_tokens if profile else 0) or LLMProfile().max_output_tokens

    @property
    def last_prompt_tokens(self) -> int:
        """返回最近一次 prompt 的 token 数。"""
        return self.get_context_tokens(self.primary_agent_name)

    def get_full_history(self, session_id: str) -> list[BaseMessage]:
        """返回完整历史消息（供外部生命周期管理使用）。"""
        return self._get_full_history(session_id, profile=self.capture_active_llm_profile())

    def append_history(
        self,
        session_id: str,
        role: Role,
        content: str | list[dict[str, Any]],
        **kwargs: Any
        ) -> int:
        """追加一条消息到历史并持久化。"""
        return self._append(session_id, role, content, **kwargs)

    def remove_last_user_message(self, session_id: str) -> None:
        """移除 History 中最后一条 user 消息并持久化。"""
        self._remove_last_user_message(session_id)

    def build_inherited_context(
        self,
        old_sid: str,
        summary: str
        ) -> str:
        """为继承会话构建初始上下文消息。"""
        from system.templates import read_template
        return (
            read_template("session_inherit.txt")
            .replace("{{old_sid}}", old_sid)
            .replace("{{summary}}", summary)
        )

    def reset_history(self, session_id: str | None = None) -> None:
        """清空当前历史并可选持久化。"""
        if session_id is not None and session_id != self.session_id:
            raise ValueError("History reset requires the current session")
        self._history = History()
        self._session_export_epoch += 1
        if session_id is not None:
            self.save_history(session_id)
        self.reset_context_tokens()

    def load_history(self, history: History) -> None:
        """从外部加载历史到当前 loop。"""
        self._history = history
        self._session_export_epoch += 1

    def _store_assistant_with_tools(
        self,
        session_id: str,
        resp: LLMResponse,
        *,
        display_stream_id: str,
        ) -> int:
        tool_calls_data: list[HistoryToolCall] = [
            HistoryToolCall(
                id=tc.id,
                type="function",
                function=FunctionCall(
                    name=tc.name,
                    arguments=json.dumps(tc.arguments, ensure_ascii=False),
                ),
            )
            for tc in resp.tool_calls
        ]
        message = CharacterConversationMessage(
            role=Role.ASSISTANT,
            character_name=self.current_character_agent,
            content=resp.content or "",
            tool_calls=tool_calls_data,
            reasoning=resp.reasoning_content,
        )
        message.bind_display_stream_id(display_stream_id)
        index = self._history.add_message(message)
        self.save_history(session_id)
        return index

    async def _emit_persisted_system_status(
        self,
        session_id: str,
        text: str
        ) -> int:
        """持久化系统状态并按同一索引实时发送。"""
        self.fail_active_goal(text)
        index = self.append_system_status(text, session_id=session_id)
        await self._frontend_sink.emit_system_message(
            session_id,
            text,
            history_index=index,
            is_system_status=True,
        )
        return index

    @staticmethod
    def _extract_text(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for block in content:
                if isinstance(block, TextBlock):
                    parts.append(block.text)
                elif isinstance(block, ImageBlock):
                    parts.append("[image_url]")
                elif isinstance(block, AudioBlock):
                    parts.append("[input_audio]")
                elif isinstance(block, dict) and block.get("type") == "text":
                    parts.append(str(block.get("text", "")))
            return "\n".join(parts)
        return str(content or "")

    # ========================================================================
    # Hooks / Skill prompts
    # ========================================================================

    def _collect_skill_prompts(self) -> list[str]:
        from entry.agent_support.messages import collect_skill_prompts
        return collect_skill_prompts()

    # ========================================================================
    # Usage / Stream 推送
    # ========================================================================

    async def _emit_stream_done(
        self,
        session_id: str,
        stream_id: str,
        finish_reason: str,
        content: str = "",
        metrics: MessageMetrics | None = None,
        *,
        activity_id: str | None = None,
        input_sequences: list[int] | None = None,
        started_at: float | None = None,
        ) -> None:
        character_name = self.current_character_agent
        try:
            await self._frontend_sink.emit_stream_done(
                session_id, stream_id, finish_reason,
                content=content,
                metrics=metrics,
            )
        except Exception:
            logger.warning(
                "Failed to emit stream_done for session=%s stream=%s",
                session_id, stream_id, exc_info=True,
            )
        finally:
            if activity_id is not None:
                status = (
                    ActivityEventStatus.interrupted
                    if finish_reason == "cancelled"
                    else ActivityEventStatus.failed
                    if finish_reason == "error"
                    else ActivityEventStatus.succeeded
                )
                self.record_activity_event(
                    ActivityEventKind.agent_response,
                    ActivityEventPhase.completed,
                    status,
                    activity_id=activity_id,
                    input_sequences=input_sequences,
                    stream_id=stream_id,
                    character_name=character_name,
                    duration_ms=(
                        max(0, int((time.monotonic() - started_at) * 1000))
                        if started_at is not None else None
                    ),
                )

    # ========================================================================
    # 会话管理（业务级）
    # ========================================================================

    async def terminate_session(self):
        logger.info("Terminating session (parent) | session=%s", self.session_id)
        result = await self._lifecycle.terminate_session()
        logger.info(
            "Terminate session complete (parent) | session=%s terminated=%s warnings=%d",
            self.session_id,
            result.terminated,
            len(result.metadata_warnings),
        )
        return result

    def _load_history_from_disk(self, session_id: str) -> History:
        if self._session_store is None:
            return History()
        try:
            history = self._session_store.read_history(session_id)
            return history if history is not None else History()
        except Exception as exc:
            logger.exception(
                "Failed to load history for session %s: %s", session_id, exc,
            )
            return History()
