"""
MultiAgentLoop — 多 Agent 广播协作循环。

继承 BaseAgentLoop，管理共享 History + 多 Agent 串行级联调度。
自身不直接调用 LLM，而是将每个 Agent 的执行委托给 MultiAgentWorker。
"""

from __future__ import annotations


from entity.puretype.soul import (
    AgentRequestSnapshot,
    MainAgentIdentity,
    MainAgentRequestSnapshot,
)
from entity.error import (
    MainAgentIdentityConflictError, RegenerationFailedError, RegenerationInterruptedError, SessionMetadataError,
)

from interface.filesystem import IFileSystem
from interface.llm_profile_store import ILLMProfileStore
from interface.runtime_system import IRuntimeSystem
from interface.session_manager import ISessionManager
from interface.sandbox import ISandbox
from interface.session_metadata_service import ISessionMetadataService
from interface.shell_manager import IShellManager

import asyncio
import json
import logging
import uuid
from collections import deque
from pathlib import Path
from typing import Any, TYPE_CHECKING

from entity.context_extension import render_context_extension_blocks
from entity.history_type import (
    History,
    CharacterConversationMessage,
)
from entity.puretype import (
    InputDelivery, LoopContinuationState, SessionStatus,
    Role, ToolAvailability, AgentContextLimit, AgentProfile, LoopMeta, Loop,
    MessageContent, LLMProfile, QueuedMessage, SessionTerminationResult,
    MainSessionActivitySource, MainSessionActivityPhase,
    ContextLimitMode, ContextLimitAction,
)
from entity.constant import (
    ApplicationState,
    USER_CHARACTER_NAME,
    MULTI_AGENT_MAX_CASCADE_DEPTH,
    LOG_PREVIEW_CHARS,
    ALL_AGENTS_CHARACTER_REF_NAME,
    DYNAMIC_SANDBOX_MANAGEMENT_TOOL_NAMES,
    INPUT_TARGETS_UNAVAILABLE_STATUS, INPUT_TARGETS_EMPTY_STATUS,
)
from system.paths import get_templates_dir
from util.message_content import text_content_blocks
from util.templates import render_multi_agent_prompt
from system.session_store import SessionStore
from entity.error import ApplicationStoppingError, LifecycleFailure
from system.lifecycle import requires_lifecycle_propagation
from entry.base_agent_loop import BaseAgentLoop, IMainSessionLoop
from entry.multi_agent_worker import MultiAgentWorker
from entity.puretype import WorkerResult
from entry.session_message_queue import SessionMessageQueue, activity_source_for_items
from entry.session_manager import assert_termination_target
from entry.input_routing import dynamic_endpoint_target
from entry.stream_history_link import emit_stream_history_link
from entry.agent_support.multimodal import blocks_from_dicts, message_body_text, summarize_message_for_log
from entry.context_compression import compress_main_session_history

if TYPE_CHECKING:
    from system.application import Application
    from interface.agent_sink import IAgentSink
    from entity.messages import ToolResultMessage
    from entry.tool_post_dispatch import ToolInputInjector

logger = logging.getLogger(__name__)

class MultiAgentLoop(BaseAgentLoop, IMainSessionLoop):
    """多 Agent 广播协作循环。

    持有共享 History 实例，管理多 Agent 串行响应的调度和级联。
    每条消息通过 ``visible_characters`` 控制可见性，
    通过 ``response_characters`` 指定下一轮响应的 Agent。
    """

    def __init__(
        self,
        app: Application,
        session_id: str,
        *,
        history: History,
        agents: dict[str, AgentProfile],
        sink: IAgentSink,
        main_agent_name: str,
        main_profile: LLMProfile | None,
        history_store_dir: Path | None = None,
        main_identity: MainAgentIdentity | None = None,
        ) -> None:
        super().__init__(app, session_id)
        self._history: History = history
        self._agents: dict[str, AgentProfile] = agents
        self._sink: IAgentSink = sink
        self._agent_names: list[str] = list(agents.keys())
        self._main_agent_name: str = main_agent_name
        self._active_llm_profile = main_profile
        self._init_main_agent_identity(main_profile, identity=main_identity)
        if self.main_agent_identity.character_name != main_agent_name:
            raise MainAgentIdentityConflictError("The main participant does not match the selected SOUL")
        self._session_store: SessionStore | None = (
            SessionStore(history_store_dir) if history_store_dir else None
        )

        # 旋转通知：old_sid → new_sid（供 gateway 层 pop_session_rotated 读取）
        self._session_rotated_notify: dict[str, str] = {}
        self._ensure_token_record_loaded()

        logger.info(
            "MultiAgentLoop initialized | session=%s agents=%d history_store=%s token_usage=%d",
            session_id, len(self._agent_names), bool(history_store_dir), self._token_record.token_usage,
        )

        # SP-4: 会话级消息队列（_process_lock 由 BaseAgentLoop.__init__ 提供）
        self._message_queue = SessionMessageQueue(self)

        # 恢复会话级已加载工具集
        self._restore_loaded_toolsets()

        # 主会话活动任务注册表（强制中断基础，IMainSessionLoop 公共实现）
        self._init_round_registry()

    # -- BaseAgentLoop 抽象方法实现 ----------------------------------------

    def get_sink(self) -> IAgentSink:
        return self._sink

    @property
    def user_character_name(self) -> str:
        return USER_CHARACTER_NAME

    def get_agents(self) -> dict[str, AgentProfile]:
        """返回当前多 Agent loop 中的 agent 配置档案副本。"""
        return dict(self._agents)

    def get_context_limits(self) -> dict[str, AgentContextLimit]:
        limits = super().get_context_limits()
        for name, agent in self._agents.items():
            if self.is_primary_agent(name):
                continue
            profile = agent.llm_profile
            limits[name] = AgentContextLimit(
                max_context_tokens=profile.max_context_tokens if profile is not None else None,
                model=profile.model if profile is not None else None,
            )
        return limits

    def _get_usage_character_names(self) -> tuple[str, ...]:
        return tuple(self._agents)

    def _get_main_identity_agents(self) -> list[str] | None:
        return list(self._agent_names)

    def _on_main_agent_identity_changing(
        self, previous: MainAgentIdentity, candidate: MainAgentIdentity,
    ) -> None:
        name = candidate.character_name
        if name == previous.character_name:
            return
        if name in self._agents:
            raise MainAgentIdentityConflictError(f"Another participant already uses {name!r}")
        with self.app.get_system(IFileSystem).open_text(
            get_templates_dir() / "multiagent" / "multi_agent_system_prompt.txt", "r", encoding="utf-8",
        ) as source:
            common = render_multi_agent_prompt(source.read(), name)
        primary = self._agents[self._main_agent_name].model_copy(update={
            "character_name": name, "system_prompts": [common],
        })
        agents = {
            name if key == self._main_agent_name else key:
            primary if key == self._main_agent_name else value
            for key, value in self._agents.items()
        }

        self.app.get_system(ISessionManager).update_multi_agent_participants(
            self.session_id, expected_loop=self, agents=list(agents),
        )
        self._agents = agents
        self._agent_names = list(agents)
        self._main_agent_name = name

    def get_mod_context_characters(self) -> tuple[str, ...]:
        return tuple(self._agents)

    async def append_user_message(
        self,
        # TODO:
        # BAD: content被恶性声明为未知的Any
        content: Any,
        *,
        display_content: Any | None = None,
        visible_characters: list[str] | None = None,
        response_characters: list[str] | None = None,
        client_message_id: str | None = None,
        **kwargs
        ) -> int:
        """追加用户消息到 History 并回显到前端。"""
        _visible = visible_characters if visible_characters else self._agent_names
        hooks_context, fixator_context = self._collect_hooks_context()
        msg = CharacterConversationMessage(
            role=Role.USER,
            character_name=USER_CHARACTER_NAME,
            content=text_content_blocks(str(content)),
            visible_characters=_visible,
            response_characters=response_characters,
            message_suffix=fixator_context,
            dynamic_message_suffix=hooks_context,
        )
        idx = self._history.add_message(msg)
        self.save_history(self.session_id)
        await self._sink.emit_user_message(
            self.session_id,
            display_content if display_content is not None else str(content),
            USER_CHARACTER_NAME,
            idx,
            visible_characters=_visible,
            response_characters=response_characters,
            client_message_id=client_message_id,
            message_suffix=render_context_extension_blocks(fixator_context, fixed=True),
            dynamic_message_suffix=msg.get_dynamic_message_suffix(),
        )
        logger.info(
            "Appended user message | session=%s index=%d content=%s",
            self.session_id, idx, summarize_message_for_log(content),
        )
        return idx

    # -- 公开接口 ----------------------------------------------------------

    # 级联入口与响应正式提交后检查参与者，工具批次后以请求固定配置复核。

    def _is_context_over_limit(self, safety_margin: int = 5000) -> bool:
        """Check each current participant against its own next-request budget."""
        for name, agent in self._agents.items():
            current_tokens = self.get_context_tokens(name)
            if current_tokens == 0:
                continue
            profile = self.capture_active_llm_profile() if self.is_primary_agent(name) else agent.llm_profile
            if profile is None:
                continue
            max_output = profile.max_output_tokens or LLMProfile().max_output_tokens
            max_context = profile.max_context_tokens or LLMProfile().max_context_tokens
            if current_tokens + max_output + safety_margin > max_context:
                return True
        return False

    async def _handle_context_limit(self) -> ContextLimitAction:
        """Choose once; compression stays here and rotation waits for Worker cleanup."""
        self.app.get_system(IRuntimeSystem).require_running()
        if self.is_interrupted() or not self.is_current_session_loop():
            return ContextLimitAction.STOP
        mode = self.app.get_system(ISessionManager).get_context_limit_state(self.session_id).mode
        if mode is ContextLimitMode.ROTATE:
            return ContextLimitAction.ROTATE
        compressed = await compress_main_session_history(self, session_id=self.session_id)
        return ContextLimitAction.CONTINUE if compressed else ContextLimitAction.STOP

    async def _check_worker_context_limit(
        self, character_name: str, profile: LLMProfile,
    ) -> ContextLimitAction:
        """Ignore invalidated measurements after tools have changed History."""
        self.app.get_system(IRuntimeSystem).require_running()
        if self.is_interrupted() or not self.is_current_session_loop():
            return ContextLimitAction.STOP
        measurement = self.get_usage_snapshot().agents.get(character_name)
        if measurement is None or measurement.prompt_tokens == 0 or profile.max_context_tokens <= 0:
            return ContextLimitAction.CONTINUE
        max_output = profile.max_output_tokens if profile.max_output_tokens > 0 else 4096
        if measurement.prompt_tokens + max_output + 5000 <= profile.max_context_tokens:
            return ContextLimitAction.CONTINUE
        return await self._handle_context_limit()

    async def _rotate_session_for_context_limit(self) -> str:
        """摘要成功后创建并切换到多Agent延续会话。"""
        from entry.session_manager import terminate_and_rotate_session

        old_sid = self.session_id
        sm = self.session_manager
        if sm is None:
            raise RuntimeError("session manager not available")

        new_sid = await terminate_and_rotate_session(
            session_id=old_sid,
            session_store=self._session_store,
            session_manager=sm,
            metadata_service=self.app.get_system(ISessionMetadataService),
            summary_context_extender=self.extend_summary_message_context,
            loop_meta=LoopMeta(
                loopType=Loop.multi,
                agents=list(self._agents.keys()),
            ),
            current_character_agent=self.current_character_agent,
        )
        from entry.session_manager import context_limit_rotation_finished_status

        self.append_system_status(
            context_limit_rotation_finished_status(new_sid),
            session_id=old_sid,
        )
        self.handoff_token_usage(old_sid, new_sid)
        new_history = (
            self._session_store.read_history(new_sid)
            if self._session_store is not None
            else None
        ) or History()
        self._history = new_history
        sm.rotate_session(old_sid, new_sid)
        from entry.session_manager import announce_context_limit_rotation

        await announce_context_limit_rotation(
            old_sid,
            new_sid,
            history_count=self._history.count,
            usage=self.get_usage_snapshot(),
            processing=self.is_processing(),
            agents=list(self._agents.keys()),
        )
        logger.info(
            "Multi-agent session rotated for context limit | old=%s new=%s",
            old_sid,
            new_sid,
        )
        return new_sid

    async def _try_rotate_session_for_context_limit(self) -> bool:
        """尝试超限旋转；元数据失败时报告并终止当前轮次。"""
        try:
            await self._rotate_session_for_context_limit()
            return True
        except Exception as exc:
            from entity.error import SessionMetadataError

            if not isinstance(exc, SessionMetadataError):
                raise
            await self.report_context_limit_rotation_blocked(
                self.session_id,
                exc,
            )
            return False

    def pop_session_rotated(self) -> str | None:
        """取出并移除旋转通知（old_sid → new_sid），供 gateway 层读取。"""
        if not self._session_rotated_notify:
            return None
        old_sid = next(iter(self._session_rotated_notify))
        return self._session_rotated_notify.pop(old_sid)

    @property
    def loop_type(self) -> Loop:
        """Return the actual multi-Agent main-session Loop type."""
        return Loop.multi

    @property
    def primary_agent_name(self) -> str:
        return self._main_agent_name

    def is_primary_agent(self, character_name: str) -> bool:
        return character_name == self._main_agent_name

    @property
    def current_character_agent(self) -> str:
        """返回当前 loop 的代表角色名。多 Agent 模式下返回首个 Agent。"""
        return self._agent_names[0] if self._agent_names else USER_CHARACTER_NAME

    # -- LLM 客户端 -------------------------------------------------------

    def clear_session(self) -> None:
        """清空 History。"""
        self._history.clear_messages()
        if self._session_store is not None:
            self.save_history(self.session_id)
        self.reset_context_tokens()
        logger.info("Cleared multi-agent session | session=%s", self.session_id)

    def get_tool_availability_scope(self) -> ToolAvailability:
        return ToolAvailability.MULTI_AGENT

    async def terminate_session(self) -> SessionTerminationResult:
        with self.app.get_system(ISessionManager).goals.termination_scope(self.session_id):
            await self.interrupt_for_termination()
            return await self._terminate_session_impl()

    async def _terminate_session_impl(self) -> SessionTerminationResult:
        """终结多Agent会话；元数据失败只作为警告。"""
        logger.info("Terminating multi-agent session | session=%s", self.session_id)
        self.interrupt()
        session_id = self.session_id
        assert_termination_target(self, session_id)
        guard = self.get_session_export_guard()
        warnings: list[str] = []
        service = self.app.get_system(ISessionMetadataService)

        try:
            await service.ensure_summary(session_id)
        except SessionMetadataError as exc:
            logger.warning(
                "Multi-agent summary unavailable during termination | session=%s error=%s",
                session_id,
                exc,
            )
            warnings.append(f"摘要生成失败：{exc}")
        assert_termination_target(self, session_id, expected_guard=guard)

        if self.session_manager is None:
            return SessionTerminationResult(
                terminated=False,
                session_id=session_id,
                error="session manager not available",
                metadata_warnings=warnings,
            )

        tags: list[str] | None = None
        try:
            tags = await service.generate_tags(
                session_id,
                self.session_manager.get_all_tags(),
            )
        except SessionMetadataError as exc:
            logger.warning(
                "Multi-agent tags unavailable during termination | session=%s error=%s",
                session_id,
                exc,
            )
            warnings.append(f"标签生成失败：{exc}")
        assert_termination_target(self, session_id, expected_guard=guard)
        if tags is not None:
            self.session_manager.set_session_tags(session_id, tags)

        assert_termination_target(self, session_id, expected_guard=guard)
        self.session_manager.archive(session_id)
        try:
            await self.app.get_system(IShellManager).stop_session(session_id)
        except Exception as exc:
            if requires_lifecycle_propagation(exc):
                raise
            logger.exception(
                "Failed to stop Shell sessions during multi-agent termination | session=%s",
                session_id,
            )
            warnings.append(f"Shell会话停止失败：{exc}")
        return SessionTerminationResult(
            terminated=True,
            session_id=session_id,
            metadata_warnings=warnings,
        )

    async def process_message(
        self,
        user_message: MessageContent,
        *,
        skip_append: bool = False,
        character_name: str = USER_CHARACTER_NAME,
        visible_characters: list[str] | None = None,
        response_characters: list[str] | None = None,
        activity_source: MainSessionActivitySource = MainSessionActivitySource.other,
        activity_id: str | None = None,
        require_tool_call: bool = False,
        input_sequences: list[int] | None = None,
        **kwargs
        ) -> str:
        """处理用户消息入口；整个串行级联共享一次主会话活动。"""
        self._cancel_event.clear()
        self._disgust_event.clear()
        owns_activity = activity_id is None
        active_id = activity_id or self.ensure_main_session_activity(activity_source)
        input_sequences = list(input_sequences or [])
        regenerating = activity_source is MainSessionActivitySource.regenerate
        try:
            async with self.reply_scope():
                current_task = asyncio.current_task()
                self.register_round_task(current_task)
                self._processing = True
                self.set_main_session_activity_phase(
                    active_id,
                    MainSessionActivityPhase.preparing,
                    stream_id=None,
                )
                try:
                    # 发送前强制配对：清理上次中断/异常残留的无配对 tool_calls
                    self._history.remove_unpaired_tool_calls()
                    self.save_history(self.session_id)
                    if self.is_interrupted():
                        logger.warning(
                            "process_message skipped: loop interrupted | session=%s",
                            self.session_id,
                        )
                        if regenerating:
                            raise RegenerationInterruptedError("Regeneration interrupted")
                        return ""

                    initial_main_request = self.prepare_main_agent_request()
                    await self.publish_main_agent_identity()
                    _visible = visible_characters if visible_characters else self._agent_names
                    if _visible == [ALL_AGENTS_CHARACTER_REF_NAME]:
                        _visible = self._agent_names
                    _response = response_characters if response_characters else self._agent_names
                    if _response == [ALL_AGENTS_CHARACTER_REF_NAME]:
                        _response = self._agent_names

                    logger.info(
                        "Received user message | session=%s content=%s visible=%s response=%s",
                        self.session_id, summarize_message_for_log(user_message), _visible, _response,
                    )

                    if not skip_append:
                        await self.append_user_message(
                            user_message,
                            visible_characters=_visible,
                            response_characters=_response,
                        )
                        logger.info(
                            "Appended user message to history | session=%s visible=%s",
                            self.session_id, _visible,
                        )

                    action = await self._cascade(
                        _response, activity_id=active_id,
                        input_sequences=input_sequences,
                        require_tool_call=require_tool_call,
                        initial_main_request=initial_main_request,
                        regenerating=regenerating,
                    )

                    if regenerating:
                        if self.is_interrupted():
                            raise RegenerationInterruptedError("Regeneration interrupted")
                        if action is ContextLimitAction.STOP and self.is_current_session_loop():
                            if self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING:
                                raise ApplicationStoppingError("Application is shutting down")
                            raise RegenerationFailedError("Regeneration stopped before completion")
                    if not self.is_current_session_loop():
                        return ""
                    if action is ContextLimitAction.STOP:
                        return ""
                    if action is ContextLimitAction.ROTATE:
                        if not await self._try_rotate_session_for_context_limit():
                            if regenerating:
                                raise RegenerationFailedError("Could not continue regeneration after reaching the context limit")
                            return ""

                    responses: list[str] = []
                    for msg in self._history.iter_messages():
                        if isinstance(msg, CharacterConversationMessage) and msg.role == Role.ASSISTANT:
                            if msg.character_name in self._agents:
                                text = message_body_text(msg)
                                responses.append(f"[{msg.character_name}]: {text}")

                    logger.info(
                        "Cascade completed | session=%s responses=%d",
                        self.session_id, len(responses),
                    )
                    return ""
                except asyncio.CancelledError as exc:
                    if regenerating and self.is_interrupted():
                        raise RegenerationInterruptedError("Regeneration interrupted") from exc
                    raise
                finally:
                    self._processing = False
                    self._cancel_event.clear()
                    self.unregister_round_task(current_task)
        finally:
            if owns_activity:
                self.finish_main_session_activity(active_id)

    # -- SP-4 会话消息队列接入 ------------------------------------------------

    def can_respond_as(self, character_name: str) -> bool:
        if character_name not in self._agents:
            return False
        return character_name == self._main_agent_name or bool(
            self._get_available_subagents([character_name])
        )

    def get_tool_input_injector(self, *, character_name: str) -> "ToolInputInjector | None":
        """Bind tool input delivery to the actual executing participant."""
        return self._message_queue.new_tool_reservation(character_name=character_name)

    def build_queued_message(self, item: QueuedMessage) -> CharacterConversationMessage:
        content = (
            blocks_from_dicts(item.content) if isinstance(item.content, list)
            else text_content_blocks(item.content)
        )
        visible = item.visible_characters or list(self._agent_names)
        if visible == [ALL_AGENTS_CHARACTER_REF_NAME]:
            visible = list(self._agent_names)
        response = item.response_characters
        if response == [ALL_AGENTS_CHARACTER_REF_NAME]:
            response = list(self._agent_names)
        hooks, fixator = self._collect_hooks_context() if item.source == "ws" else ([], [])
        return CharacterConversationMessage(
            role=Role.USER, character_name=item.character_name, content=content,
            visible_characters=visible, response_characters=response,
            message_suffix=fixator, dynamic_message_suffix=hooks,
        )

    async def run_pending_round(self, *, reservation_id: str) -> bool:
        """Reserve a batch only after acquiring this session's reply lock."""
        activity_id: str | None = None
        current_task = asyncio.current_task()
        registered = False
        try:
            async with self.reply_scope():
                items = self._message_queue.reserve_round_inputs(reservation_id=reservation_id)
                if not items:
                    return False
                require_tool_call = any(item.payload.require_tool_call for item in items)
                if require_tool_call and len(items) != 1:
                    raise LifecycleFailure("An input with an explicit tool mode must occupy a single-message batch")
                target = dynamic_endpoint_target(items[0].payload)
                activity_id = self.ensure_main_session_activity(
                    activity_source_for_items([item.payload for item in items]),
                )
                input_sequences = [item.sequence for item in items]
                self.register_round_task(current_task)
                registered = True
                self._processing = True
                self.set_main_session_activity_phase(
                    activity_id,
                    MainSessionActivityPhase.preparing,
                    stream_id=None,
                )
                try:
                    if self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING:
                        return True
                    sid = self.session_id
                    queue = self._message_queue
                    rotated: bool = queue.last_known_sid != sid
                    interrupted: bool = self._cancel_event.is_set()
                    self._cancel_event.clear()
                    self._disgust_event.clear()
                    self._history.remove_unpaired_tool_calls()
                    self.save_history(self.session_id)
                    goal_input_valid = self.prepare_goal_inputs(items)
                    should_run = (
                        goal_input_valid and not rotated
                        and not interrupted
                        and self.app.get_system(IRuntimeSystem).state is ApplicationState.RUNNING
                    )
                    selected_name = next(
                        (m.payload.llm_profile_name for m in reversed(items)
                         if m.payload.llm_profile_name is not None),
                        None,
                    )
                    selection_error: str | None = None
                    if should_run and selected_name is not None:
                        try:
                            selected = self.app.get_system(ILLMProfileStore).resolve_profile_name(
                                selected_name,
                            )
                            self.set_profile(selected)
                        except (LookupError, ValueError) as exc:
                            logger.warning(
                                "Queued multi-agent Profile selection failed | "
                                "session=%s name=%r error=%s",
                                sid,
                                selected_name,
                                exc,
                            )
                            selection_error = f"LLM Profile selection failed: {exc}"
                            should_run = False
                    initial_main_request: MainAgentRequestSnapshot | None = None
                    if should_run:
                        try:
                            initial_main_request = self.prepare_main_agent_request()
                        except MainAgentIdentityConflictError as error:
                            selection_error = str(error)
                            should_run = False
                    await self._commit_input_deliveries(items)
                    if selection_error is not None:
                        self.fail_active_goal(selection_error)
                        self.append_system_status(selection_error, session_id=sid)
                        await self._sink.emit_system_message(sid, selection_error)
                    if target is not None and not self.can_respond_as(target):
                        await self.report_unavailable_dynamic_target(target)
                        should_run = False
                    if should_run:
                        await self.publish_main_agent_identity()
                        response_item = next(
                            (m.payload for m in reversed(items)
                             if m.payload.response_characters is not None),
                            None,
                        )
                        selected_response = response_item.response_characters if response_item is not None else None
                        cascade_chars = (
                            [target] if target is not None
                            else selected_response if selected_response
                            else list(self._agent_names)
                        )
                        if cascade_chars == [ALL_AGENTS_CHARACTER_REF_NAME]:
                            cascade_chars = list(self._agent_names)
                        action = await self._cascade(
                            cascade_chars, activity_id=activity_id,
                            input_sequences=input_sequences,
                            require_tool_call=require_tool_call,
                            required_initial_character=target,
                            initial_main_request=initial_main_request,
                            report_unavailable_initial=(target is None and (
                                response_item.source == "ws" if response_item is not None
                                else items[-1].payload.source == "ws"
                            )),
                        )
                        should_run = action is not ContextLimitAction.STOP
                        if action is ContextLimitAction.ROTATE and self.is_current_session_loop():
                            should_run = await self._try_rotate_session_for_context_limit()
                    queue.last_known_sid = self.session_id
                finally:
                    self._processing = False
                    self._cancel_event.clear()

            if (self.is_current_session_loop()
                    and self.app.get_system(IRuntimeSystem).state is ApplicationState.RUNNING):
                await self.notify_round_done()
            return True
        finally:
            if activity_id is not None:
                self.finish_main_session_activity(activity_id)
            if registered:
                self.unregister_round_task(current_task)

    async def resume(self) -> str:
        """从当前历史状态恢复工具链执行。

        清除中断/厌恶标志，清理无配对 tool_calls，
        以全体 agent 为初始响应者重新启动级联。
        不追加任何 user 消息。
        返回空串（多 Agent 回复已通过 sink 独立推送前端）。
        """
        return await self._resume_from_history()

    async def run_loop_continuation(self, state: LoopContinuationState) -> None:
        await self._resume_from_history(continuation=state)

    async def _resume_from_history(
        self, *, continuation: LoopContinuationState | None = None,
    ) -> str:
        if continuation is not None and continuation.phase == "cancelled":
            return ""
        if continuation is None:
            self._cancel_event.clear()
            self._disgust_event.clear()
        activity_id = (
            continuation.activity_id if continuation is not None
            else self.ensure_main_session_activity(MainSessionActivitySource.resume)
        )
        try:
            async with self.reply_scope():
                if continuation is not None:
                    manager = self.app.get_system(ISessionManager)
                    info = manager.get(self.session_id)
                    if (continuation.phase == "cancelled" or not self.is_current_session_loop()
                            or info is None or info.status is SessionStatus.archived
                            or manager.is_session_deleting(self.session_id)):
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
                        stream_id=None,
                    )
                    if continuation is not None and self.active_llm_profile is None:
                        error_text = "No LLM Profile is selected."
                        self.fail_active_goal(error_text)
                        self.append_system_status(error_text, session_id=self.session_id)
                        await self._sink.emit_system_message(self.session_id, error_text)
                        return ""
                    self._history.remove_unpaired_tool_calls()
                    self.save_history(self.session_id)
                    try:
                        initial_main_request = self.prepare_main_agent_request()
                    except MainAgentIdentityConflictError as error:
                        if continuation is None:
                            raise
                        error_text = str(error)
                        self.fail_active_goal(error_text)
                        self.append_system_status(error_text, session_id=self.session_id)
                        await self._sink.emit_system_message(self.session_id, error_text)
                        return ""
                    await self.publish_main_agent_identity()
                    action = await self._cascade(
                        [self.primary_agent_name] if continuation is not None else list(self._agent_names),
                        activity_id=activity_id,
                        input_sequences=[],
                        initial_main_request=initial_main_request,
                    )
                    if not self.is_current_session_loop():
                        return ""
                    if action is ContextLimitAction.STOP:
                        return ""
                    if action is ContextLimitAction.ROTATE:
                        if not await self._try_rotate_session_for_context_limit():
                            return ""
                    return ""
                finally:
                    self._processing = False
                    self._cancel_event.clear()
                    self.unregister_round_task(current_task)
        finally:
            if continuation is None:
                self.finish_main_session_activity(activity_id)

    # -- 级联调度 ----------------------------------------------------------

    async def _consume_character_inputs(self, character_name: str) -> list[int]:
        """Commit a queued participant's callbacks before constructing its Worker."""
        reservation_id = uuid.uuid4().hex
        queue = self._message_queue
        items = queue.reserve_character_inputs(character_name, reservation_id=reservation_id)
        try:
            if not items:
                return []
            await self._commit_input_deliveries(items)
            return [item.sequence for item in items]
        finally:
            queue.release_input_reservation(reservation_id)

    def _get_available_subagents(self, characters: list[str]) -> list[str]:
        """从动态角色档案过滤出当前仍可用的 Agent。

        若某个 agent 的 subagent profile 已被其他会话删除，则将其从
        response_characters 中移除，后续不再接受其响应。历史消息不受影响。
        """
        from subagent.profile import CharacterProfileResolver
        from system.application import Application

        resolver = CharacterProfileResolver(
            Application.current().get_system(ISandbox),
            Application.current().get_system(ILLMProfileStore),
        )
        available_names = {
            profile.name
            for profile in resolver.discover()
            if profile.error is None and profile.llm_profile is not None
        }
        available = [c for c in characters if c in available_names]
        dropped = set(characters) - set(available)
        if dropped and self._main_agent_name in dropped:
            dropped.remove(self._main_agent_name)
        if dropped:
            logger.warning(
                "Subagent profiles dropped: %s; removing from response_characters (session=%s)",
                dropped, self.session_id,
            )
        return available

    async def _cascade(
        self,
        response_characters: list[str],
        *,
        activity_id: str,
        input_sequences: list[int],
        require_tool_call: bool = False,
        required_initial_character: str | None = None,
        initial_main_request: MainAgentRequestSnapshot | None = None,
        report_unavailable_initial: bool = False,
        regenerating: bool = False,
        ) -> ContextLimitAction:
        """串行动态队列级联调度。

        按原始 response_characters 顺序初始化动态队列，严格串行执行：
        每步弹出一个 Agent，**等待其完全完成（含 tool loop 和 History 写入）**后，
        再启动下一个。Agent 响应中指定的 response_characters 会动态调整队列：
        - 已在队列中：移到队首（优先执行）
        - 不在队列中：加到队尾
        - 自我指定：忽略

        最大深度按步数计算：len(agents) * MULTI_AGENT_MAX_CASCADE_DEPTH。
        剩余步数 ≤ 3 时注入 final-round 提示词强制收敛。
        Agent 响应正常时继续处理队列中下一个；仅当代码异常时中断队列并发送系统消息报错。

        发起者自动回调：当 Agent A 指定 B/C 响应后，A 的 pending 集合记录 {B, C}。
        每个 agent 完成时从所有 pending 中移除自身；当某发起者的 pending 清空时，
        该发起者自动入队（移到队首），每个 agent 每次级联最多自动回调 1 次。
        显式指定的 response_characters 不受回调次数限制。
        """
        # ── 构建初始队列 ──
        is_contains_main_agent = self._main_agent_name in response_characters
        filtered = self._get_available_subagents(response_characters)
        if is_contains_main_agent:
            filtered.append(self._main_agent_name)

        # 过滤不存在的 Agent 名
        valid_chars = [c for c in filtered if c in self._agents]
        invalid_chars = set(filtered) - set(valid_chars)
        if invalid_chars:
            logger.warning(
                "Ignoring unknown response_characters: %s", invalid_chars
            )

        if report_unavailable_initial:
            unavailable = [name for name in dict.fromkeys(response_characters) if name not in valid_chars]
            if unavailable:
                text = (
                    INPUT_TARGETS_UNAVAILABLE_STATUS.format(characters=", ".join(unavailable))
                    if valid_chars else INPUT_TARGETS_EMPTY_STATUS
                )
                self.append_system_status(text, session_id=self.session_id)
                await self._sink.emit_system_message(self.session_id, text)
        if required_initial_character is not None and required_initial_character not in valid_chars:
            await self.report_unavailable_dynamic_target(required_initial_character)
            return ContextLimitAction.STOP
        if not valid_chars:
            return ContextLimitAction.CONTINUE

        if (self.is_interrupted() or not self.is_current_session_loop()
                or self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING):
            return ContextLimitAction.STOP
        if self._is_context_over_limit():
            action = await self._handle_context_limit()
            if action is not ContextLimitAction.CONTINUE:
                return action

        queue: deque[str] = deque(valid_chars)
        pending_required_characters = set(valid_chars) if require_tool_call else set()
        step: int = 0
        max_steps: int = len(self._agents) * MULTI_AGENT_MAX_CASCADE_DEPTH

        # 发起者 pending 跟踪：initiator -> {待响应的 agent 名集合}
        pending_map: dict[str, set[str]] = {}
        # 发起者已自动回调次数：initiator -> 0 或 1
        callback_count: dict[str, int] = {}

        logger.info(
            "Cascade start (serial) | session=%s queue=%s max_steps=%d",
            self.session_id, list(queue), max_steps,
        )

        while queue and step < max_steps:
            if self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING:
                return ContextLimitAction.STOP
            char = queue.popleft()

            # 中断检查：用户请求停止时立即退出级联
            if self.is_interrupted():
                logger.info(
                    "Cascade interrupted by user | session=%s step=%d character=%s",
                    self.session_id, step, char,
                )
                return ContextLimitAction.STOP

            # 跳过无效 Agent
            if char not in self._agents:
                continue

            is_final = (max_steps - step) <= 3

            logger.info(
                "Cascade step | session=%s step=%d/%d character=%s final=%s queue=%s",
                self.session_id, step, max_steps, char, is_final, list(queue),
            )

            # ── 执行单个 Agent ──
            try:
                received_sequences = await self._consume_character_inputs(char)
                if self.is_interrupted() or (
                    self.app.get_system(IRuntimeSystem).state is not ApplicationState.RUNNING
                ):
                    return ContextLimitAction.STOP
                if (received_sequences or char == required_initial_character) and not self.can_respond_as(char):
                    await self.report_unavailable_dynamic_target(char)
                    return ContextLimitAction.STOP
                step_input_sequences = list(dict.fromkeys([*input_sequences, *received_sequences]))
                agent_requires_tool = char in pending_required_characters
                pending_required_characters.discard(char)
                # 非主参与者不消费入口快照，首次主槽位分发前清空级联局部值。
                initial_request: MainAgentRequestSnapshot | None = None
                if char == self._main_agent_name:
                    initial_request = initial_main_request
                    initial_main_request = None
                result = await self._run_single_agent(
                    char,
                    activity_id=activity_id,
                    input_sequences=step_input_sequences,
                    is_final_round=is_final,
                    require_tool_call=agent_requires_tool,
                    required_character_name=char if received_sequences or char == required_initial_character else None,
                    initial_main_request=initial_request,
                )
            except asyncio.CancelledError:
                # 强制中断：不启动后续参与Agent，不追加路由结果，直接退出级联
                logger.info(
                    "Cascade cancelled | session=%s character=%s step=%d",
                    self.session_id, char, step,
                )
                raise
            except ApplicationStoppingError:
                return ContextLimitAction.STOP
            except Exception:
                # Worker 已将正常工具业务失败转成结果；到达级联边界的错误，
                # 包括 History 提交后处理失败，必须终止并传播。
                logger.exception(
                    "Agent worker failed, cascade interrupted | session=%s character=%s step=%d",
                    self.session_id, char, step,
                )
                raise

            if regenerating and result.error and not self.is_interrupted():
                if not result.stop_cascade:
                    self.append_system_status(result.error, session_id=self.session_id)
                raise RegenerationFailedError(result.error, history_status_written=True)
            if self.is_interrupted() or not self.is_current_session_loop() or result.stop_cascade:
                return ContextLimitAction.STOP
            if result.context_limit_action is not ContextLimitAction.CONTINUE:
                return result.context_limit_action

            queue = deque(name for name in queue if name in self._agents)
            pending_required_characters.intersection_update(self._agents)
            for initiator, pending in list(pending_map.items()):
                retired = pending - self._agents.keys()
                if initiator not in self._agents or retired:
                    del pending_map[initiator]
                    callback_count.pop(initiator, None)
                    for retired_name in retired:
                        await self.report_unavailable_dynamic_target(retired_name)
            char = result.character_name

            # ── 中断检查：loop 被替换（如 exit_multi_agent）后立即退出 ──
            if self.is_interrupted() or not self.is_current_session_loop():
                logger.info(
                    "Cascade interrupted after agent run, skipping history write | "
                    "session=%s character=%s step=%d",
                    self.session_id, char, step,
                )
                return ContextLimitAction.STOP

            # ── 解析结果并写入 History ──
            parsed = result.parsed_json
            content_text = parsed.content

            visible = parsed.visible_characters if parsed.visible_characters else list(self._agent_names)

            # 最后一轮：强制忽略 response_characters
            response = list(parsed.response_characters) if not is_final else []

            preview = content_text[:LOG_PREVIEW_CHARS] + "..." if len(content_text) > LOG_PREVIEW_CHARS else content_text
            logger.info(
                "Agent response | session=%s character=%s step=%d content=%s visible=%s response=%s",
                self.session_id, result.character_name, step, preview,
                visible, response,
            )

            msg = CharacterConversationMessage(
                role=Role.ASSISTANT,
                character_name=result.character_name,
                content=result.assistant_content or text_content_blocks(str(content_text)),
                visible_characters=visible if visible else None,
                response_characters=response if response else None,
                reasoning=None if result.assistant_content else result.parsed_json.reasoning,
                tool_calls=None,
            )

            if result.stream_id:
                msg.bind_display_stream_id(result.stream_id)
            msg_index = self._history.add_message(msg)
            self.save_history(self.session_id)

            # 配对最终回复 metrics 并持久化
            if result.last_metrics is not None and self._session_store is not None:
                try:
                    self._session_store.merge_message_metrics([(self.session_id, msg_index, result.last_metrics)])
                except Exception:
                    logger.warning(
                        "Failed to persist message metrics for session=%s", self.session_id, exc_info=True,
                    )

            # 存盘后、history_sync 前，用同一条 stream_meta 传递权威索引及既有可见性信息。
            if result.stream_id:
                await emit_stream_history_link(
                    self._sink, self.session_id, result.stream_id, msg_index,
                    visible_characters=visible, response_characters=response,
                )

            measurement = self.get_usage_snapshot().agents.get(result.character_name)
            response_over_limit = (
                result.context_over_limit and measurement is not None and measurement.prompt_tokens > 0
            )
            if response_over_limit or self._is_context_over_limit():
                action = await self._handle_context_limit()
                if action is not ContextLimitAction.CONTINUE:
                    return action

            # ── 动态调整队列 + 发起者 pending 回调 ──
            if not is_final:
                # 1. 登记发起者的 pending（仅当 response 非空时）
                if response:
                    valid_targets = {rc for rc in response if rc in self._agents and rc != char}
                    if valid_targets:
                        pending_map[char] = valid_targets
                        callback_count.setdefault(char, 0)

                # 2. 显式 response_characters 入队逻辑（不变）
                for rc in response:
                    # 过滤：仅保留有效 Agent，排除自我指定
                    if rc not in self._agents or rc == char:
                        continue
                    if rc in queue:
                        # 已在队列中：移到队首
                        queue.remove(rc)
                        queue.appendleft(rc)
                        logger.info(
                            "Queue reorder: %s moved to front | session=%s step=%d",
                            rc, self.session_id, step,
                        )
                    else:
                        # 不在队列中：加到队尾
                        queue.append(rc)
                        logger.info(
                            "Queue append: %s added to back | session=%s step=%d",
                            rc, self.session_id, step,
                        )

                # 3. 当前完成的 agent 从所有 pending 中移除，检查回调触发
                for initiator, pending in list(pending_map.items()):
                    pending.discard(char)
                    if not pending and callback_count.get(initiator, 0) == 0:
                        # pending 清空且该 initiator 尚未回调过
                        if initiator in queue:
                            queue.remove(initiator)
                        queue.appendleft(initiator)
                        callback_count[initiator] = 1
                        logger.info(
                            "Callback enqueue: %s (pending cleared) | session=%s step=%d",
                            initiator, self.session_id, step,
                        )

            step += 1

        if step >= max_steps:
            logger.warning(
                "Cascade step limit (%d) reached for session=%s",
                max_steps, self.session_id,
            )

        logger.info(
            "Cascade completed (serial) | session=%s steps=%d",
            self.session_id, step,
        )
        return ContextLimitAction.CONTINUE

    # -- 单 Agent 执行 -----------------------------------------------------

    async def _run_single_agent(
        self,
        character_name: str,
        *,
        activity_id: str,
        input_sequences: list[int],
        is_final_round: bool = False,
        require_tool_call: bool = False,
        required_character_name: str | None = None,
        initial_main_request: MainAgentRequestSnapshot | None = None,
        ) -> WorkerResult:
        """启动单个 Agent 的 tool loop + JSON 输出。

        委托给 MultiAgentWorker 执行完整的 LLM → tool_calls → tool_result → 循环。
        """
        profile = self._agents[character_name]
        is_primary_participant = character_name == self._main_agent_name

        def request_provider() -> AgentRequestSnapshot:
            nonlocal initial_main_request
            if is_primary_participant:
                if initial_main_request is not None:
                    snapshot = initial_main_request
                    initial_main_request = None
                else:
                    snapshot = self.prepare_main_agent_request()
                request_profile = snapshot.llm_profile
                request_name = snapshot.identity.character_name
                identity = snapshot.identity
                prompts = self._agents[self._main_agent_name].system_prompts
            else:
                request_profile = profile.llm_profile
                request_name = profile.character_name
                identity = None
                prompts = profile.system_prompts
            return AgentRequestSnapshot(
                character_name=request_name, llm_profile=request_profile, system_prompts=list(prompts),
                main_identity=identity, final_round=is_final_round,
            )

        effective_tools = self.filter_tools_for_actor(
            self._get_effective_tool_definitions(), character_name,
        )
        if character_name != self._main_agent_name:
            effective_tools = [
                definition
                for definition in effective_tools
                if (definition.get("function") or {}).get("name")
                not in DYNAMIC_SANDBOX_MANAGEMENT_TOOL_NAMES
            ]

        round_id = self.begin_agentspace_round(character_name)
        try:
            worker = MultiAgentWorker(
                character_name=character_name,
                request_provider=request_provider,
                tools=effective_tools,
                sink=self._sink,
                loop=self,
                round_id=round_id,
                activity_id=activity_id,
                input_sequences=input_sequences,
                on_context_limit=self._check_worker_context_limit,
                required_character_name=required_character_name,
            )

            try:
                result = await worker.run(require_tool_call=require_tool_call)
            except asyncio.CancelledError:
                # 已返回请求已逐次登记；取消只停止级联，不重复汇总。
                raise
            except Exception:
                logger.exception(
                    "Agent worker run failed | session=%s character=%s final=%s",
                    self.session_id, character_name, is_final_round,
                )
                raise

            logger.info(
                "Agent worker done | session=%s character=%s token_usage=%d",
                self.session_id, character_name, self._token_record.token_usage,
            )
            return result
        finally:
            self.end_agentspace_round(character_name, round_id)

