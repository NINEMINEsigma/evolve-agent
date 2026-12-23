"""Shared Agent Loop contracts: Inbox, ToolContext and the main-session interface.

The single concrete execution unit is :class:`entry.agent_loop.AgentLoop`.  This
module only keeps non-persistent invocation materials and the public
``IMainSessionLoop`` contract used by gateway/system collaborators.
"""

from __future__ import annotations

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager
from typing import Any, Awaitable, Callable, ContextManager, TYPE_CHECKING

from pydantic import BaseModel, Field

from abstract.tools.tool import ToolHandlerResult, ToolPostprocessEffect
from entity.constant import (
    ALL_AGENTS_CHARACTER_REF_NAME,
    DYNAMIC_ENDPOINT_TARGET_UNAVAILABLE_STATUS,
    MAIN_SESSION_INTERRUPT_FORCE_CANCEL_TIMEOUT,
    MAIN_SESSION_INTERRUPT_TIMEOUT,
    SYSTEM_CHARACTER_NAME,
    SYSTEM_QUIESCE_TIMEOUT_SECONDS,
    USER_CHARACTER_NAME,
)
from entity.history_type import (
    AssistantReplyMessage, CharacterConversationMessage, HistoryMessage,
    ToolResultMessage, UserMessage as HistoryUserMessage,
)
from entity.error import LifecycleFailure
from entity.puretype import (
    PreparedScript,
    AgentContextLimit,
    AgentOutputEvent,
    GoalMutationGuard,
    GoalStatus,
    InputDelivery,
    LLMProfile,
    LoopContinuationState,
    MainAgentIdentity,
    MainAgentIdentityOutput,
    MainAgentRequestSnapshot,
    MainSessionActivityPhase,
    MainSessionActivitySnapshot,
    MainSessionActivitySource,
    MainSessionInterruptResult,
    MessageHookDefinition,
    MessageMetrics,
    SessionMessageEntry,
    SystemMessageOutput,
    TokenUsageRecord,
)
from entity.puretype_after import (
    InboxMessageInput,
    InterruptInput,
)
from entry.agent_support.multimodal import (
    extract_tool_call_meta,
    extract_tool_embedded_messages,
    project_message_display_content,
)
from llm_clients.message_view import message_suffixes

if TYPE_CHECKING:
    from entry.agent_loop import AgentLoop
    from entry.tool_post_dispatch import ToolInputInjector
    from entry.session_message_queue import SessionMessageQueue
    from interface.agent_input import IAgentInputTerminal
    from interface.agent_interaction import IAgentInteraction
    from interface.agent_output import IAgentOutputTerminal
    from interface.runtime_system import IRuntimeSystem
    from system.application import Application
    from system.context import RuntimeContext

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Inbox — 由 InputDeliveryBuffer 驱动的子会话输入事件终端
# ---------------------------------------------------------------------------

class Inbox:
    """由 InputDeliveryBuffer 驱动的子会话输入事件队列。"""

    def __init__(self, runtime: "IRuntimeSystem") -> None:
        from entry.input_delivery import InputDeliveryBuffer

        self._buffer = InputDeliveryBuffer[InboxMessageInput](runtime)
        self._wake_event: asyncio.Event = asyncio.Event()
        self._wake_pending: bool = False

    def _wake(self) -> None:
        self._wake_pending = True
        self._wake_event.set()

    def publish(self, event: InboxMessageInput, *, ready: bool = True) -> int:
        """登记一条子会话输入事件并唤醒等待中的循环。"""
        sequence = self._buffer.accept(event, ready=ready)
        if ready:
            self._wake()
        return sequence

    def publish_if_idle(self, event: InboxMessageInput) -> int | None:
        """仅在 Inbox 无待处理输入时原子登记一条消息事件。"""
        if self._buffer.uncommitted():
            return None
        sequence = self._buffer.accept_if_empty(event)
        if sequence is None:
            return None
        self._wake()
        return sequence

    def mark_ready(self, sequence: int) -> None:
        self._buffer.mark_ready(sequence)
        self._wake()

    def pending_deliveries(self) -> list[InputDelivery[InboxMessageInput]]:
        """返回尚未完成 History 交接的输入记录。"""
        return self._buffer.uncommitted()

    def reserve_pending(self, *, reservation_id: str) -> list[InputDelivery[InboxMessageInput]]:
        return self._buffer.reserve_pending(reservation_id=reservation_id)

    def reserve_shutdown(self, *, reservation_id: str) -> list[InputDelivery[InboxMessageInput]]:
        return self._buffer.reserve_shutdown(reservation_id=reservation_id)

    def mark_appended(
        self,
        sequence: int,
        history_index: int
        ) -> None:
        self._buffer.mark_appended(sequence, history_index)

    def mark_persisted(self, sequences: list[int]) -> None:
        self._buffer.mark_persisted(sequences)

    def mark_ephemeral(self, sequences: list[int]) -> None:
        self._buffer.mark_ephemeral(sequences)

    def release_reservation(self, reservation_id: str) -> None:
        self._buffer.release_reservation(reservation_id)

    def freeze(self) -> None:
        self._buffer.freeze()
        self._wake()

    async def wait(self) -> None:
        """阻塞直到有新消息、显式唤醒或收件箱被冻结。"""
        while True:
            if self._wake_pending or self._buffer.uncommitted() or self._buffer.frozen:
                self._wake_pending = False
                self._wake_event.clear()
                return
            await self._wake_event.wait()

    def wake(self) -> None:
        """立即唤醒等待中的循环。"""
        self._wake()

    @property
    def frozen(self) -> bool:
        return self._buffer.frozen

    @property
    def has_pending(self) -> bool:
        return bool(self._buffer.uncommitted())

    @property
    def buffer(self):
        """返回内部记录表，仅供所属循环完成交接。"""
        return self._buffer


# ---------------------------------------------------------------------------
# ToolContext — 传递给工具 handler 的运行时上下文
# ---------------------------------------------------------------------------

class ToolContext(BaseModel):
    """工具执行时注入的运行时上下文。"""
    model_config = {"arbitrary_types_allowed": True}

    loop: "AgentLoop"
    session_id: str = ""
    # 当前回复轮次的唯一 ID；所有明确 ws: 文件接触共用该 ID。
    round_id: str
    # 非持久化 LLM 流标识，用于撤销当前流中未接受或被压缩的工具卡片。
    stream_id: str = ""
    # 当前执行 agent 的角色名
    character_name: str = ""
    # 当前请求或固定实例的完整配置；None明确表示无配置，不隐式读取全局。
    llm_profile: LLMProfile | None = None
    goal_guard: GoalMutationGuard | None = None
    prepared_script: PreparedScript | None = Field(default=None, exclude=True, repr=False)

    _evolution_requested: bool = False

    def request_evolution(self) -> None:
        """登记本次工具调用的进化意图（非持久化）。"""
        self._evolution_requested = True

    @property
    def evolution_requested(self) -> bool:
        return self._evolution_requested

    def consume_evolution_request(self) -> bool:
        """读取并清除意图标记；仅由工具执行收尾路径调用。"""
        requested = self._evolution_requested
        self._evolution_requested = False
        return requested

    @property
    def app(self) -> "Application":
        from system.application import Application
        return Application.current()

    @property
    def runtime_context(self) -> "RuntimeContext":
        from interface.runtime_system import IRuntimeSystem
        return self.app.get_system(IRuntimeSystem).context

    @property
    def resource_session_id(self) -> str:
        """返回长期资源归属的主会话 ID。"""
        return self.loop.get_resource_session_id()

    @property
    def interaction(self) -> "IAgentInteraction":
        return self.loop.interaction

    @property
    def output_terminal(self) -> "IAgentOutputTerminal":
        return self.loop.output_terminal

    @property
    def is_interrupted(self) -> bool:
        return self.loop.is_interrupted()

    def agentspace_access(
        self,
        paths: Sequence[tuple[str, bool]] = (),
        *,
        lock_only_paths: Sequence[tuple[str, bool]] = (),
    ) -> ContextManager[None]:
        """Lock explicit access targets and any additional lock-only paths for this reply."""
        from entity.puretype import AgentspaceLockOwner
        from interface.agentspace_service import IAgentspaceService

        from entry.dream_memory import observe_agentspace_access

        observe_agentspace_access(self.resource_session_id, paths)
        owner = AgentspaceLockOwner(
            owner_id=self.round_id,
            session_id=self.session_id,
            character_name=self.character_name,
            round_id=self.round_id,
        )
        return self.app.get_system(IAgentspaceService).agent_access(owner, [*paths, *lock_only_paths])


# ---------------------------------------------------------------------------
# _serialize_message_entry — 公共消息序列化函数
# ---------------------------------------------------------------------------

def _serialize_message_entry(
    msg: HistoryMessage,
    index: int,
    fallback_character: str = "assistant",
    metrics: MessageMetrics | None = None
    ) -> SessionMessageEntry:
    """将单条 History 消息序列化为前端展示用的 SessionMessageEntry。"""
    content = project_message_display_content(msg)

    character_name = msg.character_name or fallback_character
    visible_characters: list[str] | None = None
    response_characters: list[str] | None = None
    message_suffix: str | None = None
    dynamic_message_suffix: str | None = None
    reasoning_content: str | None = None
    tool_calls: list[dict[str, Any]] | None = None

    if isinstance(msg, CharacterConversationMessage):
        visible_characters = msg.visible_characters
        response_characters = msg.response_characters
    if isinstance(msg, HistoryUserMessage):
        message_suffix, dynamic_message_suffix = message_suffixes(msg)
    if isinstance(msg, AssistantReplyMessage):
        from util.assistant_content import reply_reasoning_text
        reasoning_content = reply_reasoning_text(msg.parts)
        tool_calls = [
            {"id": call.id, "type": "function", "function": {
                "name": call.name,
                "arguments": call.arguments if isinstance(call.arguments, str) else json.dumps(
                    call.arguments, ensure_ascii=False, allow_nan=False,
                ),
            }} for call in msg.get_tool_calls()
        ] or None

    requires_response = True if isinstance(msg, HistoryUserMessage) else None

    from entity.messages import SystemStatusMessage
    is_system_status = isinstance(msg, SystemStatusMessage)

    tool_call_meta: dict[str, Any] | None = None
    if isinstance(msg, ToolResultMessage):
        tool_call_meta = extract_tool_call_meta(msg)

    return SessionMessageEntry(
        role=msg.role.value,
        content=content,
        index=index,
        character_name=character_name,
        visible_characters=visible_characters,
        response_characters=response_characters,
        message_suffix=message_suffix,
        dynamic_message_suffix=dynamic_message_suffix,
        reasoning_content=reasoning_content,
        requires_response=requires_response,
        tool_calls=tool_calls,
        tool_call_meta=tool_call_meta,
        tool_call_id=msg.tool_call_id if isinstance(msg, ToolResultMessage) else None,
        embedded_messages=extract_tool_embedded_messages(msg) if isinstance(msg, ToolResultMessage) else None,
        is_error=msg.is_error if isinstance(msg, ToolResultMessage) else None,
        metrics=metrics,
        is_system_status=is_system_status,
    )


# ---------------------------------------------------------------------------
# IMainSessionLoop — 主会话公开契约与共享轮次/中断实现
# ---------------------------------------------------------------------------

class IMainSessionLoop(ABC):
    """Shared main-session contract without a second Loop implementation."""

    def _init_main_agent_identity(
        self, profile: LLMProfile | None, *, identity: MainAgentIdentity | None = None,
    ) -> None:
        from interface.runtime_system import IRuntimeSystem
        from system.soul import read_main_agent_identity

        owner_id = self.loop.get_session_export_guard()[0]
        self._main_agent_identity = (
            identity.model_copy(update={"owner_id": owner_id, "revision": 1})
            if identity is not None else read_main_agent_identity(
                self.loop.app.get_system(IRuntimeSystem).context.agentspace,
                profile, owner_id=owner_id, revision=1,
            )
        )
        self._identity_reload_requested = False
        self._identity_notified: tuple[str, int] | None = None

    @property
    def main_agent_identity(self) -> MainAgentIdentity:
        return self._main_agent_identity

    @property
    def identity_refresh_pending(self) -> bool:
        return self._identity_reload_requested

    def prepare_main_agent_request(self) -> MainAgentRequestSnapshot:
        from interface.runtime_system import IRuntimeSystem
        from system.soul import read_main_agent_identity, resolve_soul_files

        profile = self.capture_active_llm_profile()
        agentspace = self.loop.app.get_system(IRuntimeSystem).context.agentspace
        selection = resolve_soul_files(agentspace, profile)
        previous = self.main_agent_identity
        if self._identity_reload_requested or previous.soul_file != selection.soul_file:
            candidate = read_main_agent_identity(
                agentspace, profile, owner_id=previous.owner_id, revision=previous.revision + 1,
            )
            self._on_main_agent_identity_changing(previous, candidate)
            self._main_agent_identity = candidate
            self._identity_reload_requested = False
        return MainAgentRequestSnapshot(llm_profile=profile, identity=self.main_agent_identity)

    def request_identity_refresh(self) -> None:
        self._identity_reload_requested = True

    def _on_main_agent_identity_changing(
        self, previous: MainAgentIdentity, candidate: MainAgentIdentity,
    ) -> None:
        pass

    def _get_main_identity_agents(self) -> list[str] | None:
        return None

    def is_primary_agent(self, character_name: str) -> bool:
        return character_name == self.primary_agent_name

    async def publish_main_agent_identity(self) -> None:
        identity = self.main_agent_identity
        token = (self.loop.session_id, identity.revision)
        if token == self._identity_notified:
            return
        await self.loop.publish_output(MainAgentIdentityOutput(
            session_id=self.loop.session_id,
            identity=identity,
            agents=self._get_main_identity_agents(),
        ))
        self._identity_notified = token

    # -- 主会话活动任务管理（强制中断基础）---------------------------------

    def _init_round_registry(self) -> None:
        self._interrupt_lock: asyncio.Lock = asyncio.Lock()
        self._active_round_task: asyncio.Task | None = None
        self._reply_tasks: set[asyncio.Task[Any]] = set()

    @asynccontextmanager
    async def reply_scope(self) -> AsyncIterator[None]:
        from interface.runtime_system import IRuntimeSystem

        runtime = self.loop.app.get_system(IRuntimeSystem)
        task = asyncio.current_task()
        if task is None:
            raise LifecycleFailure("Reply operation requires an asyncio task")
        with runtime.admission():
            queue = self.loop.message_queue
            if queue is not None:
                queue.require_reply_admission()
            self._reply_tasks.add(task)
        entered = False
        try:
            queue = self.loop.message_queue
            if queue is not None:
                await queue.wait_handoff()
            async with self.loop._process_lock:
                runtime.require_running()
                if queue is not None:
                    queue.require_reply_admission()
                entered = True
                yield
        except BaseException as original:
            queue = self.loop.message_queue
            if queue is not None:
                queue.fail_outgoing_continuation()
            if isinstance(original, Exception):
                try:
                    self.loop.fail_active_goal(f"Session reply failed: {original}")
                except BaseException as closure:
                    raise BaseExceptionGroup("Session reply and goal closure failed", [original, closure]) from None
            raise
        finally:
            queue = self.loop.message_queue
            if entered and queue is not None:
                queue.abort_tool_reservations()
            self._reply_tasks.discard(task)
            if queue is not None:
                queue.request_idle_check()

    async def wait_reply_tasks(self) -> None:
        from entity.error import ApplicationStoppingError

        tasks = tuple(self._reply_tasks)
        if asyncio.current_task() in tasks:
            raise LifecycleFailure("Reply task cannot wait for itself")
        if tasks:
            await asyncio.wait(tasks)
            for task in tasks:
                if not task.cancelled():
                    error = task.exception()
                    if error is not None and not isinstance(error, ApplicationStoppingError):
                        raise error

    async def stop_reply_tasks(self) -> None:
        from entity.error import ApplicationStoppingError

        tasks = tuple(self._reply_tasks)
        if asyncio.current_task() in tasks:
            raise LifecycleFailure("Reply task cannot synchronously wait for itself")
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        if tasks:
            done, pending = await asyncio.wait(tasks, timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)
            failures = []
            for task in done:
                if not task.cancelled():
                    error = task.exception()
                    if error is not None and not isinstance(error, ApplicationStoppingError):
                        failures.append(error)
            if pending:
                failures.append(LifecycleFailure("Main session reply tasks did not finish"))
            if failures:
                raise BaseExceptionGroup("Main reply shutdown failed", failures)

    def register_round_task(self, task: asyncio.Task | None) -> None:
        """登记已经取得处理锁的当前主会话回复任务。"""
        if task is None:
            return
        old = self._active_round_task
        if old is task:
            return
        if old is not None and not old.done():
            message = (
                f"Overlapping active round tasks for session={self.loop.session_id}: "
                f"old={old.get_name()} new={task.get_name()}"
            )
            logger.error(message)
            raise RuntimeError(message)
        self._active_round_task = task

    def unregister_round_task(self, task: asyncio.Task | None) -> None:
        """注销主会话回复任务；仅匹配当前登记任务时清除。"""
        if task is not None and self._active_round_task is task:
            self._active_round_task = None

    @property
    @abstractmethod
    def primary_agent_name(self) -> str:
        """Return the actual main Agent, not a representative participant."""
        ...

    def has_pending_replies(self) -> bool:
        return bool(self._reply_tasks)

    def active_round_task(self) -> asyncio.Task | None:
        return self._active_round_task

    def has_active_round(self) -> bool:
        """以「是否存在登记的活动任务」判定主会话是否忙碌，而非 _processing。"""
        task = self._active_round_task
        return task is not None and not task.done()

    async def interrupt_for_termination(self) -> None:
        """Stop the captured reply before waiting for termination resources."""
        task = self.active_round_task()
        if task is asyncio.current_task():
            return
        result = await self.input_terminal.dispatch(InterruptInput(
            reason="goal_cancel", expected_round_task=task, match_expected_round=True,
        ))
        if result.status not in ("idle", "cancelled") or self.has_active_round():
            raise LifecycleFailure("Cannot terminate a session while its reply is still active")

    async def request_interrupt(
        self,
        *,
        reason: str = "user",
        timeout: float = MAIN_SESSION_INTERRUPT_TIMEOUT,
        expected_round_task: asyncio.Task | None = None,
        match_expected_round: bool = False,
        ) -> MainSessionInterruptResult:
        """Dispatch an authoritative interrupt input event through the input terminal."""
        return await self.input_terminal.dispatch(InterruptInput(
            reason=reason,
            timeout=timeout,
            expected_round_task=expected_round_task,
            match_expected_round=match_expected_round,
        ))

    async def _execute_interrupt(self, event: InterruptInput) -> MainSessionInterruptResult:
        """强制中断当前主会话轮次并等待收尾确认（权威结果）。"""
        from interface.runtime_system import IRuntimeSystem
        from interface.sandbox import ISandbox
        from interface.session_manager import ISessionManager

        reason = event.reason
        timeout = event.timeout
        expected_round_task = event.expected_round_task
        match_expected_round = event.match_expected_round
        sid = self.loop.session_id
        if reason == "user":
            from entity.constant.session_goals import GOAL_USER_CANCEL_REASON
            goals = self.loop.app.get_system(ISessionManager).goals
            goals.invalidate(sid)
            goals.end_active(sid, status=GoalStatus.cancelled, reason=GOAL_USER_CANCEL_REASON)
        started = asyncio.get_running_loop().time()
        async with self._interrupt_lock:
            task = self._active_round_task
            if match_expected_round and task is not expected_round_task:
                return MainSessionInterruptResult(accepted=True, status="idle", session_id=sid, reason=reason)
            queue = self.loop.message_queue
            cancelled_continuation = queue is not None and queue.cancel_loop_continuations()
            if task is None or task.done():
                return MainSessionInterruptResult(
                    accepted=True, status="cancelled" if cancelled_continuation else "idle",
                    session_id=sid, reason=reason,
                )

            self.loop._cancel_event.set()

            try:
                self.loop.app.get_system(ISandbox).kill_active(sid)
            except Exception:
                logger.warning(
                    "kill_active failed during interrupt | session=%s", sid, exc_info=True,
                )

            try:
                await asyncio.wait_for(asyncio.shield(task), timeout=timeout)
            except asyncio.TimeoutError:
                logger.warning(
                    "Interrupt cooperative cleanup timed out; forcing round cancellation | "
                    "session=%s task=%s",
                    sid,
                    task.get_name(),
                )
                task.cancel()
            except asyncio.CancelledError:
                if task.cancelled():
                    logger.info(
                        "Interrupt completed by target task cancellation | session=%s elapsed_ms=%d",
                        sid,
                        int((asyncio.get_running_loop().time() - started) * 1000),
                    )
                    return MainSessionInterruptResult(
                        accepted=True, status="cancelled", session_id=sid, reason=reason,
                    )
                raise
            except Exception as exc:
                logger.exception("Interrupt cooperative cleanup failed | session=%s", sid)
                return MainSessionInterruptResult(
                    accepted=True, status="failed", session_id=sid, reason=reason,
                    error=f"{type(exc).__name__}: {exc}",
                )
            else:
                logger.info(
                    "Interrupt completed cooperatively | session=%s elapsed_ms=%d",
                    sid,
                    int((asyncio.get_running_loop().time() - started) * 1000),
                )
                return MainSessionInterruptResult(
                    accepted=True, status="cancelled", session_id=sid, reason=reason,
                )

            try:
                await asyncio.wait_for(
                    asyncio.shield(task),
                    timeout=MAIN_SESSION_INTERRUPT_FORCE_CANCEL_TIMEOUT,
                )
            except asyncio.TimeoutError:
                total_timeout = timeout + MAIN_SESSION_INTERRUPT_FORCE_CANCEL_TIMEOUT
                logger.error(
                    "Interrupt forced cleanup timed out | session=%s task=%s timeout=%.3f",
                    sid,
                    task.get_name(),
                    total_timeout,
                )
                return MainSessionInterruptResult(
                    accepted=True, status="timeout", session_id=sid, reason=reason,
                    error=f"round cleanup exceeded {total_timeout}s",
                )
            except asyncio.CancelledError:
                if not task.cancelled():
                    raise
            except Exception as exc:
                logger.exception("Interrupt forced cleanup failed | session=%s", sid)
                return MainSessionInterruptResult(
                    accepted=True, status="failed", session_id=sid, reason=reason,
                    error=f"{type(exc).__name__}: {exc}",
                )

            logger.info(
                "Interrupt completed after forced cancellation | session=%s elapsed_ms=%d",
                sid,
                int((asyncio.get_running_loop().time() - started) * 1000),
            )
            return MainSessionInterruptResult(
                accepted=True, status="cancelled", session_id=sid, reason=reason,
            )

    @property
    def loop(self) -> "AgentLoop":
        """The unified AgentLoop is its own implementation object."""
        return self  # type: ignore[return-value]

    def ensure_main_session_activity(
        self,
        source: MainSessionActivitySource,
        *,
        character_name: str | None = None
        ) -> str:
        return self.loop.ensure_main_session_activity(
            source,
            character_name=character_name,
        )

    def set_main_session_activity_phase(
        self,
        activity_id: str,
        phase: MainSessionActivityPhase,
        *,
        stream_id: str | None = None,
        character_name: str | None = None
        ) -> None:
        self.loop.set_main_session_activity_phase(
            activity_id,
            phase,
            stream_id=stream_id,
            character_name=character_name,
        )

    def get_main_session_activity(self) -> MainSessionActivitySnapshot | None:
        return self.loop.get_main_session_activity()

    def finish_main_session_activity(self, activity_id: str) -> None:
        self.loop.finish_main_session_activity(activity_id)

    def is_active(self) -> bool:
        return self.loop.is_active()

    @property
    @abstractmethod
    def current_character_agent(self) -> str:
        """返回当前 loop 对应的 agent 角色名，用于 History 视图过滤。"""

    @abstractmethod
    def pop_session_rotated(self) -> str | None:
        """取出并移除 session 旋转通知（old_sid → new_sid）。"""

    @abstractmethod
    def get_token_usage(self) -> int:
        """返回当前会话累计 token 消耗。"""

    @abstractmethod
    def get_context_tokens(self, character_name: str | None = None) -> int:
        """返回当前上下文 token 数。"""

    def get_usage_snapshot(self) -> TokenUsageRecord:
        return self.loop.get_usage_snapshot()

    def iter_context_profiles(self) -> Iterator[tuple[str, LLMProfile | None]]:
        """Yield the current participants and their profiles for synchronous inspection."""
        yield self.primary_agent_name, self.capture_active_llm_profile()

    def get_context_limits(self) -> dict[str, AgentContextLimit]:
        return {
            name: AgentContextLimit(
                max_context_tokens=profile.max_context_tokens if profile is not None else None,
                model=profile.model if profile is not None else None,
            )
            for name, profile in self.iter_context_profiles()
        }

    @abstractmethod
    def set_profile(self, profile: LLMProfile | None) -> None:
        """切换主会话的活动 Profile；None 表示明确无配置。"""

    @abstractmethod
    def capture_active_llm_profile(self) -> LLMProfile | None:
        """Capture the latest committed main-session Profile."""

    def get_tool_input_injector(self, *, character_name: str) -> "ToolInputInjector | None":
        """Return per-call input reservation material independently of the tool body."""
        return None

    @abstractmethod
    def can_respond_as(self, character_name: str) -> bool:
        """Return whether this main-session Loop can respond as the named Agent."""
        ...

    async def report_unavailable_directed_target(self, character_name: str) -> None:
        """Persist and display an accepted input's unavailable response target."""
        text = DYNAMIC_ENDPOINT_TARGET_UNAVAILABLE_STATUS.format(character_name=character_name)
        self.loop.append_system_status(text, session_id=self.loop.session_id)
        await self.loop.publish_output(SystemMessageOutput(
            session_id=self.loop.session_id, content=text,
        ))

    def set_on_round_done(self, cb: Callable[[IMainSessionLoop], Awaitable[None]] | None) -> None:
        self.loop._on_round_done = cb

    def get_on_round_done(self) -> Callable[[IMainSessionLoop], Awaitable[None]] | None:
        return self.loop._on_round_done

    async def notify_round_done(self) -> None:
        callback = self.get_on_round_done()
        if callback is not None:
            await callback(self)

    def is_current_session_loop(self) -> bool:
        from interface.session_manager import ISessionManager

        return self.loop.app.get_system(ISessionManager).get_loop(self.loop.session_id) is self

    @property
    @abstractmethod
    def input_terminal(self) -> "IAgentInputTerminal":
        """Return this Loop's public input terminal."""

    @property
    @abstractmethod
    def output_terminal(self) -> "IAgentOutputTerminal":
        """Return this Loop's public output subscription terminal."""

    @property
    @abstractmethod
    def interaction(self) -> "IAgentInteraction":
        """Return the injected approval/question interaction backend."""

    async def publish_output(self, event: AgentOutputEvent) -> None:
        """Publish one formal output event to this Loop's subscribers."""
        await self.output_terminal.publish(event)

    @abstractmethod
    async def consume_pending_round(self, *, reservation_id: str) -> bool:
        """Reserve inputs after taking the reply lock; return whether any were taken."""
