"""
MultiAgentLoop — 多 Agent 广播协作循环。

继承 BaseAgentLoop，管理共享 History + 多 Agent 串行级联调度。
自身不直接调用 LLM，而是将每个 Agent 的执行委托给 MultiAgentWorker。
"""

from __future__ import annotations

from interface.llm_profile_store import ILLMProfileStore
from interface.runtime_system import IRuntimeSystem
from interface.sandbox import ISandbox
from interface.session_metadata_service import ISessionMetadataService
from interface.shell_manager import IShellManager

import asyncio
import json
import logging
from collections import deque
from pathlib import Path
from typing import Any, TYPE_CHECKING

from abstract.llm.client import BaseLLMClient
from entity.messages import (
    History,
    CharacterConversationMessage,
)
from entity.puretype import (
    InputDelivery,
    Role, ToolAvailability, AgentConfig, LoopMeta, Loop, TokenUsageRecord,
    MessageContent, LLMProfile, QueuedMessage, SessionTerminationResult,
    MainSessionActivitySource, MainSessionActivityPhase,
)
from entity.constant import (
    ApplicationState,
    USER_CHARACTER_NAME,
    MULTI_AGENT_MAX_CASCADE_DEPTH,
    LOG_PREVIEW_CHARS,
    ALL_AGENTS_CHARACTER_REF_NAME,
    DYNAMIC_SANDBOX_MANAGEMENT_TOOL_NAMES,
)
from util.pathutils import get_templates_dir
from util.templates import render_multi_agent_prompt
from system.session_store import SessionStore
from entity.error import ApplicationStoppingError, LifecycleFailure
from system.lifecycle import requires_lifecycle_propagation
from system.prompt import build_dynamic_sandbox_spaces_block
from entry.base_agent_loop import BaseAgentLoop, IMainSessionLoop
from entry.multi_agent_worker import MultiAgentWorker
from entity.puretype import WorkerResult
from entry.session_message_queue import SessionMessageQueue, activity_source_for_items
from entry.stream_history_link import emit_stream_history_link
from entry.agent_support.multimodal import content_to_text, summarize_message_for_log, blocks_from_dicts

if TYPE_CHECKING:
    from system.application import Application
    from interface.agent_sink import IAgentSink
    from entity.messages import ToolResultMessage
    from entry.tool_post_dispatch import ResultFieldInjector

logger = logging.getLogger(__name__)

# 运行时加载的模板缓存
_Final_Round_Prompt: str | None = None


class AgentProfile:
    """单个 Agent 的运行时档案，持有可序列化配置 + 不可序列化的运行时资源。"""

    def __init__(
        self,
        character_name: str,
        system_prompts: list[str],
        tools: list[dict],
        llm_client: BaseLLMClient | None,
        config: AgentConfig,
        llm_profile: LLMProfile | None = None
        ) -> None:
        self.character_name: str = character_name
        self.system_prompts: list[str] = system_prompts
        self.tools: list[dict] = tools
        self.llm_client: BaseLLMClient | None = llm_client
        self.config: AgentConfig = config
        # 当前 agent 的 LLM 配置，供 MultiAgentWorker 传递给 ToolContext
        self.llm_profile: LLMProfile | None = llm_profile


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
        history_store_dir: Path | None = None
        ) -> None:
        super().__init__(app, session_id)
        self._history: History = history
        self._agents: dict[str, AgentProfile] = agents
        self._sink: IAgentSink = sink
        self._agent_names: list[str] = list(agents.keys())
        self._main_agent_name: str = main_agent_name
        main_agent = agents.get(self._main_agent_name)
        self._active_llm_profile = (
            main_agent.llm_profile if main_agent is not None else None
        )
        self._session_store: SessionStore | None = (
            SessionStore(history_store_dir) if history_store_dir else None
        )

        # token 消耗统计：从磁盘恢复历史累计值，避免从普通模式切换后覆盖已有消耗
        self._token_record: TokenUsageRecord = TokenUsageRecord()
        # 旋转通知：old_sid → new_sid（供 gateway 层 pop_session_rotated 读取）
        self._session_rotated_notify: dict[str, str] = {}
        if self._session_store is not None:
            try:
                self._token_record = self._session_store.read_token_usage(session_id)
            except Exception as exc:
                logger.warning(
                    "Failed to load token usage for session %s: %s", session_id, exc
                )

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

    def get_mod_context_characters(self) -> tuple[str, ...]:
        return tuple(self._agents)

    async def append_user_message(
        self,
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
            content=str(content),
            visible_characters=_visible,
            response_characters=response_characters,
            message_suffix=fixator_context or None,
            dynamic_message_suffix=hooks_context or None,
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
            message_suffix=fixator_context or None,
            dynamic_message_suffix=hooks_context or None,
        )
        logger.info(
            "Appended user message | session=%s index=%d content=%s",
            self.session_id, idx, summarize_message_for_log(content),
        )
        return idx

    # -- 公开接口 ----------------------------------------------------------

    # 上下文超限检测已在 MultiAgentWorker tool loop 内 per-agent 实现（见 _cascade 中的 context_over_limit 检查）。
    # 以下 _is_context_over_limit 仅为 process_message 级别的兜底检测。

    def _is_context_over_limit(self, safety_margin: int = 5000) -> bool:
        """检查最后一次 LLM 调用的 prompt_tokens 是否超过全局上下文上限。

        per-agent 的超限检测已在 Worker tool loop 内通过 max_context_tokens 完成，
        此方法作为兜底：当 Worker 使用全局 RuntimeContext 配置时（max_context_tokens=0），
        回退到主 agent 配置的上限检测。
        """
        if self._token_record.prompt_tokens == 0:
            return False
        # 从主 agent 的 AgentConfig 获取上下文上限（不再依赖已删除的 ctx.llm_* 字段）
        main_agent = self._agents.get(self._main_agent_name)
        if main_agent is None and self._agents:
            main_agent = next(iter(self._agents.values()))
        if main_agent is None:
            return False
        max_output = main_agent.config.max_output_tokens or LLMProfile().max_output_tokens
        max_context = main_agent.config.max_context_tokens or LLMProfile().max_context_tokens
        return (
            self._token_record.prompt_tokens + max_output + safety_margin
        ) > max_context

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
            token_usage=self.get_token_usage(),
            context_tokens=self.get_context_tokens(),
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
    def primary_agent_name(self) -> str:
        return self._main_agent_name

    def is_primary_agent(self, character_name: str) -> bool:
        return character_name == self._main_agent_name

    @property
    def current_character_agent(self) -> str:
        """返回当前 loop 的代表角色名。多 Agent 模式下返回首个 Agent。"""
        return self._agent_names[0] if self._agent_names else USER_CHARACTER_NAME

    def get_token_usage(self) -> int:
        """返回会话级累计总 token 消耗（含普通模式已累积部分）。"""
        # NOTE: 不调用 _ensure_token_record_loaded — MultiAgentLoop 在构造函数中已从磁盘恢复
        return self._token_record.token_usage

    def get_context_tokens(self) -> int:
        """返回最近一次 LLM 调用的 prompt_tokens。

        多 Agent 模式下各 agent 的上下文不同，该值仅为最近一次 agent 调用的上下文快照，
        不代表整个多 Agent 会话的统一上下文占用。
        """
        # NOTE: 不调用 _ensure_token_record_loaded — MultiAgentLoop 在构造函数中已从磁盘恢复
        return self._token_record.prompt_tokens

    # -- LLM 客户端 -------------------------------------------------------

    def set_profile(self, profile: LLMProfile | None) -> None:
        """同步切换 MultiAgentLoop 的主 Agent Profile；子 Agent 不变。"""
        main_agent = self._agents.get(self._main_agent_name)
        if main_agent is None:
            raise RuntimeError("MultiAgentLoop has no main Agent profile")

        client = None
        if profile is not None:
            from abstract.llm.loader import create_llm_client
            client = create_llm_client(
                profile.llm_client_name,
                self.app.get_system(IRuntimeSystem).context,
                profile,
            )
            main_agent.config.base_url = profile.base_url
            main_agent.config.model = profile.model
            main_agent.config.api_key = profile.api_key or None
            main_agent.config.max_output_tokens = profile.max_output_tokens
            main_agent.config.max_context_tokens = profile.max_context_tokens
            main_agent.config.client_type = profile.llm_client_name

        main_agent.llm_client = client
        main_agent.llm_profile = profile
        self._active_llm_profile = profile

        from buildin_tools.multiagenttools.profile_builder import _resolve_main_agent_prompts
        common_prompt = main_agent.system_prompts[-1:] if main_agent.system_prompts else []
        main_agent.system_prompts = _resolve_main_agent_prompts(
            self._main_agent_name,
            main_agent.config,
            self.app.get_system(IRuntimeSystem).context,
            self.app.get_system(ISandbox),
            profile=profile,
            session_id=self.session_id,
        ) + common_prompt

        if self._session_store is not None:
            self._session_store.write_active_profile_name(
                self.session_id,
                profile.name if profile is not None else "",
            )

    def clear_session(self) -> None:
        """清空 History。"""
        self._history.clear_messages()
        logger.info("Cleared multi-agent session | session=%s", self.session_id)

    def get_tool_availability_scope(self) -> ToolAvailability:
        return ToolAvailability.MULTI_AGENT

    async def terminate_session(self) -> SessionTerminationResult:
        from interface.session_manager import ISessionManager
        with self.app.get_system(ISessionManager).goals.termination_scope(self.session_id):
            await self.interrupt_for_termination()
            return await self._terminate_session_impl()

    async def _terminate_session_impl(self) -> SessionTerminationResult:
        """终结多Agent会话；元数据失败只作为警告。"""
        logger.info("Terminating multi-agent session | session=%s", self.session_id)
        self.interrupt()
        warnings: list[str] = []
        service = self.app.get_system(ISessionMetadataService)

        try:
            await service.ensure_summary(self.session_id)
        except Exception as exc:
            logger.warning(
                "Multi-agent summary unavailable during termination | session=%s error=%s",
                self.session_id,
                exc,
            )
            warnings.append(f"摘要生成失败：{exc}")

        if self.session_manager is None:
            return SessionTerminationResult(
                terminated=False,
                session_id=self.session_id,
                error="session manager not available",
                metadata_warnings=warnings,
            )

        try:
            tags = await service.generate_tags(
                self.session_id,
                self.session_manager.get_all_tags(),
            )
            self.session_manager.set_session_tags(self.session_id, tags)
        except Exception as exc:
            logger.warning(
                "Multi-agent tags unavailable during termination | session=%s error=%s",
                self.session_id,
                exc,
            )
            warnings.append(f"标签生成失败：{exc}")

        self.session_manager.archive(self.session_id)
        try:
            await self.app.get_system(IShellManager).stop_session(self.session_id)
        except Exception as exc:
            logger.exception(
                "Failed to stop Shell sessions during multi-agent termination | session=%s",
                self.session_id,
            )
            warnings.append(f"Shell会话停止失败：{exc}")
        return SessionTerminationResult(
            terminated=True,
            session_id=self.session_id,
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
                        return ""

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

                    await self._cascade(
                        _response, activity_id=active_id,
                        input_sequences=input_sequences,
                        require_tool_call=require_tool_call,
                    )

                    if self._token_record.prompt_tokens > 0 and self._is_context_over_limit():
                        logger.warning(
                            "Context limit reached after cascade, rotating | session=%s",
                            self.session_id,
                        )
                        if not await self._try_rotate_session_for_context_limit():
                            return ""

                    responses: list[str] = []
                    for msg in self._history.iter_messages():
                        if isinstance(msg, CharacterConversationMessage) and msg.role == Role.ASSISTANT:
                            if msg.character_name in self._agents:
                                text = msg.content if isinstance(msg.content, str) else str(msg.content)
                                responses.append(f"[{msg.character_name}]: {text}")

                    logger.info(
                        "Cascade completed | session=%s responses=%d",
                        self.session_id, len(responses),
                    )
                    return ""
                finally:
                    self._processing = False
                    self._cancel_event.clear()
                    self.unregister_round_task(current_task)
        finally:
            if owns_activity:
                self.finish_main_session_activity(active_id)

    # -- SP-4 会话消息队列接入 ------------------------------------------------

    def get_result_field_injector(self) -> "ResultFieldInjector | None":
        """SP-4：返回队列的链中注入回调。"""
        return self._message_queue.new_tool_reservation()

    def build_queued_message(self, item: QueuedMessage) -> CharacterConversationMessage:
        content = blocks_from_dicts(item.content) if isinstance(item.content, list) else item.content
        visible = item.visible_characters or list(self._agent_names)
        if visible == [ALL_AGENTS_CHARACTER_REF_NAME]:
            visible = list(self._agent_names)
        response = item.response_characters
        if response == [ALL_AGENTS_CHARACTER_REF_NAME]:
            response = list(self._agent_names)
        hooks, fixator = self._collect_hooks_context() if item.source == "ws" else (None, None)
        return CharacterConversationMessage(
            role=Role.USER, character_name=item.character_name, content=content,
            visible_characters=visible, response_characters=response,
            message_suffix=fixator or None, dynamic_message_suffix=hooks or None,
        )

    async def run_pending_round(self, items: list[InputDelivery[QueuedMessage]]) -> str | None:
        """由会话消息队列驱动一轮多Agent回复，并覆盖完整轮次后收尾。"""
        if not items:
            return None
        require_tool_call = any(item.payload.require_tool_call for item in items)
        if require_tool_call and len(items) != 1:
            raise LifecycleFailure("A required-tool input must occupy a single-message batch")

        activity_id = self.ensure_main_session_activity(activity_source_for_items([item.payload for item in items]))
        input_sequences = [item.sequence for item in items]
        current_task = asyncio.current_task()
        registered = False
        try:
            async with self.reply_scope():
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
                        return None
                    sid = self.session_id
                    queue = self._message_queue
                    rotated: bool = queue.last_known_sid != sid
                    interrupted: bool = self._cancel_event.is_set()
                    self._cancel_event.clear()
                    self._disgust_event.clear()
                    self._history.remove_unpaired_tool_calls()
                    self.save_history(self.session_id)
                    goal_input_valid = self.prepare_goal_inputs(items)
                    await self._commit_input_deliveries(items)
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
                    if should_run and selected_name is not None:
                        try:
                            selected = self.app.get_system(ILLMProfileStore).resolve_profile_name(
                                selected_name,
                            )
                            self.set_profile(selected)
                        except (LookupError, ValueError, RuntimeError) as exc:
                            logger.warning(
                                "Queued multi-agent Profile selection failed | "
                                "session=%s name=%r error=%s",
                                sid,
                                selected_name,
                                exc,
                            )
                            self.fail_active_goal(f"LLM Profile selection failed: {exc}")
                            await self._sink.emit_system_message(
                                sid, f"LLM Profile 切换失败：{exc}",
                            )
                            should_run = False

                    if should_run:
                        selected_response = next(
                            (m.payload.response_characters for m in reversed(items)
                             if m.payload.response_characters is not None),
                            None,
                        )
                        cascade_chars = (
                            selected_response
                            if selected_response
                            else list(self._agent_names)
                        )
                        if cascade_chars == [ALL_AGENTS_CHARACTER_REF_NAME]:
                            cascade_chars = list(self._agent_names)
                        await self._cascade(
                            cascade_chars, activity_id=activity_id,
                            input_sequences=input_sequences,
                            require_tool_call=require_tool_call,
                        )
                        if (
                            self._token_record.prompt_tokens > 0
                            and self._is_context_over_limit()
                        ):
                            if not await self._try_rotate_session_for_context_limit():
                                return ""
                    queue.last_known_sid = self.session_id
                finally:
                    self._processing = False
                    self._cancel_event.clear()

            if self._on_round_done is not None:
                await self._on_round_done(self)
            return None
        finally:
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
        self._cancel_event.clear()
        self._disgust_event.clear()
        activity_id = self.ensure_main_session_activity(MainSessionActivitySource.resume)
        try:
            async with self.reply_scope():
                current_task = asyncio.current_task()
                self.register_round_task(current_task)
                self._processing = True
                self.set_main_session_activity_phase(
                    activity_id,
                    MainSessionActivityPhase.preparing,
                    stream_id=None,
                )
                try:
                    self._history.remove_unpaired_tool_calls()
                    self.save_history(self.session_id)
                    # 以全体 agent 为初始响应者重新启动级联
                    await self._cascade(
                        list(self._agent_names),
                        activity_id=activity_id,
                        input_sequences=[],
                    )
                    if self._token_record.prompt_tokens > 0 and self._is_context_over_limit():
                        if not await self._try_rotate_session_for_context_limit():
                            return ""
                    return ""
                finally:
                    self._processing = False
                    self._cancel_event.clear()
                    self.unregister_round_task(current_task)
        finally:
            self.finish_main_session_activity(activity_id)

    # -- 级联调度 ----------------------------------------------------------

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
        require_tool_call: bool = False
        ) -> None:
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

        if not valid_chars:
            return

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
                return
            char = queue.popleft()

            # 中断检查：用户请求停止时立即退出级联
            if self.is_interrupted():
                logger.info(
                    "Cascade interrupted by user | session=%s step=%d character=%s",
                    self.session_id, step, char,
                )
                return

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
                agent_requires_tool = char in pending_required_characters
                pending_required_characters.discard(char)
                result = await self._run_single_agent(
                    char,
                    activity_id=activity_id,
                    input_sequences=input_sequences,
                    is_final_round=is_final,
                    require_tool_call=agent_requires_tool,
                )
            except asyncio.CancelledError:
                # 强制中断：不启动后续参与Agent，不追加路由结果，直接退出级联
                logger.info(
                    "Cascade cancelled | session=%s character=%s step=%d",
                    self.session_id, char, step,
                )
                raise
            except ApplicationStoppingError:
                return
            except Exception:
                # Worker 已将正常工具业务失败转成结果；到达级联边界的错误，
                # 包括 History 提交后处理失败，必须终止并传播。
                logger.exception(
                    "Agent worker failed, cascade interrupted | session=%s character=%s step=%d",
                    self.session_id, char, step,
                )
                raise

            if result.stop_cascade:
                return

            # ── 超限检查：任一 Agent 超限则立即中断级联 ──
            if result.context_over_limit:
                logger.warning(
                    "Context over limit detected, cascade interrupted | "
                    "session=%s character=%s step=%d",
                    self.session_id, char, step,
                )
                break

            # ── 中断检查：loop 被替换（如 exit_multi_agent）后立即退出 ──
            if self.is_interrupted():
                logger.info(
                    "Cascade interrupted after agent run, skipping history write | "
                    "session=%s character=%s step=%d",
                    self.session_id, char, step,
                )
                return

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
                content=str(content_text),
                visible_characters=visible if visible else None,
                response_characters=response if response else None,
                reasoning=result.parsed_json.reasoning,
                tool_calls=None,
                message_suffix=None,
            )

            msg_index = self._history.add_message(msg)
            self.save_history(self.session_id)

            # 配对最终回复 metrics 并持久化
            if result.last_metrics is not None:
                result.collected_metrics.append((self.session_id, msg_index, result.last_metrics))
            if result.collected_metrics and self._session_store is not None:
                try:
                    self._session_store.merge_message_metrics(result.collected_metrics)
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

    # -- 单 Agent 执行 -----------------------------------------------------

    async def _run_single_agent(
        self,
        character_name: str,
        *,
        activity_id: str,
        input_sequences: list[int],
        is_final_round: bool = False,
        require_tool_call: bool = False
        ) -> WorkerResult:
        """启动单个 Agent 的 tool loop + JSON 输出。

        委托给 MultiAgentWorker 执行完整的 LLM → tool_calls → tool_result → 循环。
        """
        profile = self._agents[character_name]
        llm_client = profile.llm_client
        if llm_client is None:
            raise RuntimeError(
                f"No LLM client available for Agent {character_name!r}"
            )

        # 构建该 Agent 视角的 History 视图；
        # dynamic_message_suffix 已在 append_user_message 中设置，由 History 自动附加。
        history_view = self._history.get_messages(
            current_character_agent=character_name,
            )

        logger.info(
            "Agent worker start | session=%s character=%s history_len=%d final=%s",
            self.session_id, character_name, len(history_view), is_final_round,
        )

        # 最后一轮：追加 final-round 提示词
        system_prompts = profile.system_prompts
        dynamic_spaces_block = build_dynamic_sandbox_spaces_block(self.app.get_system(ISandbox))
        if dynamic_spaces_block:
            system_prompts = system_prompts + [dynamic_spaces_block]
        logger.info(
            "Agent worker system prompts | session=%s character=%s is_final=%s prompt_count=%d total_len=%d",
            self.session_id, character_name, is_final_round, len(system_prompts), sum(len(p) for p in system_prompts),
        )
        if is_final_round:
            global _Final_Round_Prompt
            if _Final_Round_Prompt is None:
                template_path = get_templates_dir() / "multiagent" / "multi_agent_final_round_prompt.txt"
                with open(template_path, "r", encoding="utf-8") as f:
                    _Final_Round_Prompt = render_multi_agent_prompt(f.read(), character_name)
            system_prompts = system_prompts + [_Final_Round_Prompt]
            logger.info(
                "Agent worker final round prompt appended | session=%s character=%s new_prompt_count=%d",
                self.session_id, character_name, len(system_prompts),
            )

        effective_tools = self.filter_tools_for_actor(self._get_effective_tool_definitions(), character_name)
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
                system_prompts=system_prompts,
                history=history_view,
                tools=effective_tools,
                llm_client=llm_client,
                sink=self._sink,
                loop=self,
                round_id=round_id,
                activity_id=activity_id,
                input_sequences=input_sequences,
                max_context_tokens=profile.config.max_context_tokens,
                max_output_tokens=profile.config.max_output_tokens,
                llm_profile=profile.llm_profile,
            )

            try:
                result = await worker.run(require_tool_call=require_tool_call)
            except asyncio.CancelledError:
                # 强制中断：worker 内部已固化部分输出；此处聚合 token 后上抛，
                # _cascade 捕获 CancelledError 后停止级联，不启动后续参与Agent。
                self._aggregate_worker_usage(worker)
                raise
            except Exception:
                logger.exception(
                    "Agent worker run failed | session=%s character=%s final=%s",
                    self.session_id, character_name, is_final_round,
                )
                # 即使 worker 异常，也要把已累加的 token 消耗同步回 loop，避免部分消耗丢失
                self._aggregate_worker_usage(worker)
                # 持久化 worker 已收集的 metrics
                if worker._collected_metrics and self._session_store is not None:
                    try:
                        self._session_store.merge_message_metrics(worker._collected_metrics)
                    except Exception:
                        logger.warning(
                            "Failed to persist message metrics for session=%s", self.session_id, exc_info=True,
                        )
                raise

            self._aggregate_worker_usage(worker, result)

            logger.info(
                "Agent worker done | session=%s character=%s token_usage=%d",
                self.session_id, character_name, self._token_record.token_usage,
            )
            return result
        finally:
            self.end_agentspace_round(character_name, round_id)

    def _aggregate_worker_usage(
        self,
        worker: MultiAgentWorker,
        result: WorkerResult | None = None
        ) -> None:
        """将 worker 的 token 消耗聚合到 loop 级累计值，并持久化、推送前端。"""
        total_token_usage = result.total_token_usage if result is not None else worker.total_token_usage
        last_prompt_tokens = result.last_prompt_tokens if result is not None else worker.last_prompt_tokens

        if total_token_usage:
            self._token_record.token_usage += total_token_usage
            self._token_record.prompt_tokens = last_prompt_tokens
            self._persist_token_usage(self.session_id)
            # 异步推送在前端展示；_push_usage_update 内部捕获异常，不会阻塞级联
            try:
                asyncio.get_running_loop().create_task(
                    self._push_usage_update(self.session_id)
                )
            except RuntimeError:
                # 无运行事件循环时（如同步测试场景），忽略推送
                pass
