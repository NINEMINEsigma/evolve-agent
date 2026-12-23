"""子 Agent 编排器 — 按主会话管理子 Agent 生命周期。

职责：
- 每个主会话拥有独立的子 Agent 上下文
- 管理子 Agent 启动、运行和停止生命周期
- 事件驱动 waiter（结果收集 + 消息注入，由 _start_subagent/_start_taskagent 启动）
- 工具操作代理（chat / approve / stop）
- 优雅关闭
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Callable, Coroutine, Iterator

from fastapi import WebSocket

from entity.constant import (
    DEFAULT_MAIN_AGENT_CHARACTER_NAME,
    SYSTEM_CHARACTER_NAME,
    USER_CHARACTER_NAME,
    SUBAGENT_TEMP_DIR_NAME,
    SUBAGENT_HISTORY_SUFFIX,
    SUBAGENT_DISPLAY_MAX_COUNTER,
    SYSTEM_QUIESCE_TIMEOUT_SECONDS,
)
from entity.history_type import AssistantReplyMessage, FormalBlock, HistoryMessage, ToolResultMessage, UserMessage
from entity.puretype import (
    ToolDangerLevel,
    LLMProfile,
    CharacterProfile,
    SubAgentStatus,
    SubAgentFeedback,
    SubAgentLaunchResult,
    SubAgentChatResult,
    SubAgentApprovalResult,
    SubAgentStopResult,
    SubAgentSnapshot,
    SubAgentSnapshotResponse,
    SubAgentUpdate,
    QueuedMessage,
    AgentOutputEvent,
    ApprovalPendingOutput,
    ApprovalDecisionOutput,
    AssistantMessageOutput,
    HistoryUpdatedOutput,
    ProgressOutput,
    StreamDeltaOutput,
    StreamDoneOutput,
    SubAgentStateOutput,
    SubagentUpdateOutput,
    SystemMessageOutput,
    ToolCallOutput,
    ToolCallsDiscardedOutput,
    ToolResultOutput,
    UsageUpdateOutput,
    UserMessageOutput,
)
from entity.puretype_after import InboxMessageInput
from entity.error import ApplicationStoppingError, LifecycleFailure, SessionAccessError, SubAgentPresentationError
from entry.agent_support.multimodal import project_message_display_content
from gateway.notifications import get_subagent_update_socket, push_subagent_update
from system.lifecycle import TaskOwner, requires_lifecycle_propagation
from system.templates import read_template
from util.assistant_content import reply_display_parts, reply_reasoning_text
from util.message_content import parse_content_blocks, text_content_blocks
from interface.agent_output import IAgentOutputSubscriber, IAgentOutputSubscription
from interface.frontend_sink import IFrontendSink
from interface.filesystem import IFileSystem
from interface.history_persistence import IHistoryPersistenceSystem
from interface.approval_system import IApprovalSystem
from interface.agentspace_service import IAgentspaceService
from interface.cron_router import ICronRouter
from interface.llm_profile_store import ILLMProfileStore
from interface.modality_capability_system import IModalityCapabilitySystem
from interface.runtime_system import IRuntimeSystem
from interface.sandbox import ISandbox
from interface.session_manager import ISessionManager
from interface.subagent_orchestrator import Decision, ISubAgentOrchestrator
from interface.tool_registry import IToolRegistry
from entry.base_agent_loop import IMainSessionLoop
from entry.agent_loop import (
    AgentLoop,
    SUB_MESSAGE_SEPARATOR,
    format_user_message,
    format_user_message_blocks,
)
from entry.agent_sink import ParentAgentInteraction
from entry.input_terminal import build_inbox_input, build_queued_input
from entity.puretype import SubAgentFeedbackDelivery

from .context import build_subagent_context, build_taskagent_context
from .feedback_projection import project_subagent_user_feedback

logger = logging.getLogger(__name__)


def _parse_tool_arguments(arguments: str | dict[str, Any]) -> dict[str, Any]:
    """解析 History 中的工具参数；非法 JSON 或非对象参数直接抛出异常。"""
    parsed = json.loads(arguments) if isinstance(arguments, str) else arguments
    if not isinstance(parsed, dict):
        raise ValueError("Tool arguments must be a JSON object")
    return parsed


def _history_feedback(
    message: HistoryMessage, *, history_index: int, separate_reasoning: bool,
) -> Iterator[SubAgentFeedback]:
    """Project one History entry for a snapshot or startup replay."""
    if isinstance(message, UserMessage):
        yield project_subagent_user_feedback(message, history_index=history_index)
    elif isinstance(message, AssistantReplyMessage):
        content = project_message_display_content(message)
        reasoning = reply_reasoning_text(message.parts)
        if content or (reasoning and not separate_reasoning):
            yield SubAgentFeedback(
                role="assistant",
                content=content,
                character_name=message.character_name,
                reasoning=reasoning,
                reply_parts=reply_display_parts(message.parts) if message.presentation is None else None,
            )
        elif reasoning:
            yield SubAgentFeedback(
                role="reasoning", reasoning=reasoning, character_name=message.character_name,
            )
        for call in message.get_tool_calls():
            yield SubAgentFeedback(
                role="tool_call",
                tool_call_id=call.id,
                tool_name=call.name,
                tool_args=_parse_tool_arguments(call.arguments),
                character_name=message.character_name,
            )
    elif isinstance(message, ToolResultMessage):
        yield SubAgentFeedback(
            role="tool_result",
            tool_call_id=message.tool_call_id,
            content=project_message_display_content(message),
            is_error=message.is_error,
            character_name=message.character_name,
        )


class _ChildOutputSubscriber(IAgentOutputSubscriber):
    """Subscribes to one child Loop and converts formal output events upward."""

    def __init__(self, context: "_OrchestratorContext", session_id: str, name: str) -> None:
        self._context = context
        self._session_id = session_id
        self._name = name

    async def deliver_output_event(self, event: AgentOutputEvent) -> None:
        ctx = self._context
        sid = self._session_id
        name = self._name
        if isinstance(event, SubAgentStateOutput):
            ctx._queue_subagent_update(sid, name, None)
            return
        if isinstance(event, UserMessageOutput):
            ctx._queue_subagent_update(sid, name, SubAgentFeedback(
                role="user",
                content=event.content,
                character_name=event.character_name,
                history_index=event.message_index,
                context_ready=event.context_ready,
                message_suffix=event.message_suffix,
                dynamic_message_suffix=event.dynamic_message_suffix,
            ))
            return
        if isinstance(event, AssistantMessageOutput):
            ctx._queue_subagent_update(sid, name, SubAgentFeedback(
                role="assistant",
                content=event.content,
                reasoning=event.reasoning,
                reply_parts=event.reply_parts,
                character_name=event.character_name,
            ))
            return
        if isinstance(event, ToolCallOutput):
            ctx._queue_subagent_update(sid, name, SubAgentFeedback(
                role="tool_call",
                tool_call_id=event.tool_call_id,
                tool_name=event.tool_name,
                tool_args=event.args,
                character_name=event.character_name,
            ))
            return
        if isinstance(event, ToolResultOutput):
            ctx._queue_subagent_update(sid, name, SubAgentFeedback(
                role="tool_result",
                tool_call_id=event.tool_call_id,
                tool_name=event.tool_name,
                content=event.content,
                is_error=event.is_error,
                character_name=event.character_name,
            ))
            return
        if isinstance(event, ApprovalPendingOutput):
            ctx._queue_subagent_update(sid, name, SubAgentFeedback(
                role="approval_pending",
                tool_call_id=event.tool_call_id,
                tool_name=event.tool_name,
                tool_args=event.tool_args,
            ))
            return
        if isinstance(event, ApprovalDecisionOutput):
            ctx._queue_subagent_update(sid, name, SubAgentFeedback(
                role="approval_decision",
                tool_call_id=event.tool_call_id,
                tool_name=event.tool_name,
                content=event.content,
            ))
            return
        if isinstance(event, StreamDeltaOutput):
            if event.delta or event.reply_parts:
                ctx._queue_subagent_update(sid, name, SubAgentFeedback(
                    role="assistant",
                    content=event.delta,
                    reasoning=event.reasoning_delta,
                    reply_parts=event.reply_parts,
                    character_name=event.character_name,
                ))
            if event.tool_call_delta is not None:
                ctx._queue_subagent_update(sid, name, SubAgentFeedback(role="tool_call_delta"))
            return
        if isinstance(event, StreamDoneOutput):
            await self._forward(ctx, StreamDoneOutput(
                session_id=ctx._parent_session_id,
                stream_id=event.stream_id,
                finish_reason=event.finish_reason,
                content=event.content,
                metrics=event.metrics,
                discard=event.discard,
            ), warn=True)
            return
        if isinstance(event, UsageUpdateOutput):
            await self._forward(ctx, event, warn=False)
            return
        if isinstance(event, ProgressOutput):
            await self._forward(ctx, ProgressOutput(
                session_id=ctx._parent_session_id,
                tool_name=event.tool_name,
                payload=event.payload,
            ), warn=True)
            return
        if isinstance(event, SubagentUpdateOutput):
            await self._forward(ctx, SubagentUpdateOutput(
                session_id=ctx._parent_session_id,
                payload=event.payload,
            ), warn=True)
            return
        if isinstance(event, SystemMessageOutput):
            await self._forward(ctx, SystemMessageOutput(
                session_id=ctx._parent_session_id,
                content=event.content,
                history_index=event.history_index,
                is_system_status=event.is_system_status,
            ), warn=True)
            return
        if isinstance(event, (HistoryUpdatedOutput, ToolCallsDiscardedOutput)):
            return
        raise LifecycleFailure(f"Unsupported child output event: {event.kind.value}")

    @staticmethod
    async def _forward(ctx: "_OrchestratorContext", event: AgentOutputEvent, *, warn: bool) -> None:
        try:
            await ctx._forward_parent_output(event)
        except Exception:
            if not warn:
                raise
            logger.warning(
                "Failed to forward child output event | kind=%s parent=%s",
                event.kind.value, ctx._parent_session_id, exc_info=True,
            )


class _OrchestratorContext:
    """单个主会话的子 Agent 上下文。"""

    def __init__(
        self,
        parent_session_id: str,
        session_manager: ISessionManager,
        next_publication_sequence: Callable[[], int],
        on_failure: Callable[[BaseException], None],
        ) -> None:
        self._next_publication_sequence = next_publication_sequence
        self._on_failure = on_failure
        self._parent_session_id: str = parent_session_id
        self._session_manager = session_manager
        self._active: dict[str, AgentLoop] = {}
        self._active_task: dict[str, asyncio.Task] = {}
        self._subagent_names: dict[str, str] = {}  # session_id -> registry_name
        self._starting: dict[str, str] = {}  # session_id -> registry_name, startup registration
        self._startup_tasks: dict[str, asyncio.Task] = {}
        self._waiter_tasks: dict[str, asyncio.Task] = {}  # SP-5 D4：per-subagent event waiter
        self._output_subscriptions: dict[str, IAgentOutputSubscription] = {}
        self._notifications = TaskOwner(f"child-notifications:{parent_session_id}", on_failure)
        self._pending_updates: deque[tuple[WebSocket, SubAgentUpdate]] = deque()
        self._notification_drain: asyncio.Task[None] | None = None
        self._interrupted: bool = False
        self._shutting_down: bool = False

    def _subscribe_child_output(self, session_id: str, loop: AgentLoop, name: str) -> None:
        interaction = ParentAgentInteraction(loop)
        loop.set_interaction(interaction)
        subscription = loop.output_terminal.subscribe(
            _ChildOutputSubscriber(self, session_id, name),
        )
        self._output_subscriptions[session_id] = subscription

    def _unsubscribe_child_output(self, session_id: str, loop: AgentLoop | None = None) -> None:
        subscription = self._output_subscriptions.pop(session_id, None)
        if subscription is not None:
            subscription.unsubscribe()
        if loop is not None:
            loop.output_terminal.close()

    def _unsubscribe_all_child_output(self) -> None:
        for session_id, subscription in tuple(self._output_subscriptions.items()):
            subscription.unsubscribe()
            loop = self._active.get(session_id)
            if loop is not None:
                loop.output_terminal.close()
        self._output_subscriptions.clear()

    async def _forward_parent_output(self, event: AgentOutputEvent) -> None:
        parent_loop = self._session_manager.get_loop(self._parent_session_id)
        if parent_loop is None:
            return
        await parent_loop.loop.publish_output(event)

    async def _drain_subagent_updates(self) -> None:
        try:
            while self._pending_updates:
                ws, update = self._pending_updates.popleft()
                await push_subagent_update(self._parent_session_id, update, expected_ws=ws)
        finally:
            self._notification_drain = None

    # ── 启动 ────────────────────────────────────────────────────────

    async def launch(
        self,
        name: str,
        profile: CharacterProfile,
        initial_prompt: str,
        user_name: str,
        message_type: str,
        parent_session_id: str,
        history_path: str | None = None
        ) -> SubAgentLaunchResult:
        """启动一个子 Agent 会话。"""
        if self._shutting_down:
            return SubAgentLaunchResult(
                success=False,
                error="Sub-agent context is shutting down.",
            )
        # 同一主会话下同一 subagent 只能有一个活跃或启动中实例。
        for active_sid, active_name in self._subagent_names.items():
            if active_name == name:
                sub = self._active.get(active_sid)
                if sub is not None and not sub.completed and not sub.terminated:
                    return SubAgentLaunchResult(
                        success=False,
                        error=f"Sub-agent '{name}' is already active in this parent session.",
                    )
        if name in self._starting.values():
            return SubAgentLaunchResult(
                success=False,
                error=f"Sub-agent '{name}' is still starting in this parent session.",
            )
        session_id = f"{parent_session_id}_{uuid.uuid4().hex[:12]}"

        self._starting[session_id] = name
        try:
            await self._run_startup(
                session_id,
                self._start_subagent(
                    session_id, name, profile,
                    initial_prompt, user_name, message_type, history_path,
                ),
                task_name=f"subagent-start-{session_id[:16]}",
            )
        except BaseException as exc:
            if requires_lifecycle_propagation(exc):
                self._observe_startup_presentation_failure(exc)
                raise
            if not isinstance(exc, Exception):
                raise
            error = f"Failed to start sub-agent '{name}': {type(exc).__name__}: {exc}"
            logger.exception("Subagent startup failed | session=%s name=%s", session_id, name)
            try:
                self._notify_start_failure(session_id, name, error)
            except SubAgentPresentationError as notification_error:
                failure = ExceptionGroup("Child startup and failure notification failed", [exc, notification_error])
                self._on_failure(failure)
                raise failure from None
            return SubAgentLaunchResult(
                success=False,
                session_id=session_id,
                error=error,
            )
        finally:
            self._starting.pop(session_id, None)

        return SubAgentLaunchResult(
            success=True,
            session_id=session_id,
        )

    # ── taskagent 启动/停止 ─────────────────────────────────────────

    async def launch_taskagent(
        self,
        parent_session_id: str,
        prompt: str,
        profile: LLMProfile
        ) -> SubAgentLaunchResult:
        """使用调用时活动 Profile快照启动一次性临时Agent。"""
        if self._shutting_down:
            return SubAgentLaunchResult(
                success=False,
                error="Sub-agent context is shutting down.",
            )
        session_id = f"{parent_session_id}_{uuid.uuid4().hex[:12]}"

        self._starting[session_id] = "taskagent"
        try:
            await self._run_startup(
                session_id,
                self._start_taskagent(session_id, prompt, profile),
                task_name=f"taskagent-start-{session_id[:16]}",
            )
        except BaseException as exc:
            if requires_lifecycle_propagation(exc):
                self._observe_startup_presentation_failure(exc)
                raise
            if not isinstance(exc, Exception):
                raise
            error = f"Failed to start task-agent: {type(exc).__name__}: {exc}"
            logger.exception("Taskagent startup failed | session=%s", session_id)
            try:
                self._notify_start_failure(session_id, "taskagent", error)
            except SubAgentPresentationError as notification_error:
                failure = ExceptionGroup("Child startup and failure notification failed", [exc, notification_error])
                self._on_failure(failure)
                raise failure from None
            return SubAgentLaunchResult(
                success=False,
                session_id=session_id,
                error=error,
            )
        finally:
            self._starting.pop(session_id, None)

        return SubAgentLaunchResult(
            success=True,
            session_id=session_id,
        )

    async def _start_taskagent(
        self,
        session_id: str,
        prompt: str,
        profile: LLMProfile
        ) -> None:
        """创建临时子 Agent（统一 AgentLoop 显式配置）并以 asyncio.Task 启动。"""
        parent_loop = self._require_agent_loop()
        await parent_loop.loop.app.get_system(IHistoryPersistenceSystem).wait_if_paused()
        parent_ctx = parent_loop.loop.app.get_system(IRuntimeSystem).context
        ctx = build_taskagent_context(profile, parent_ctx)

        loop = AgentLoop(
            parent_loop.loop.app,
            session_id,
            subagent_context=ctx,
            parent_session_id=self._parent_session_id,
            parent_character_agent=parent_loop.current_character_agent,
            name="taskagent",
            prompt_mode="task",
            max_tool_danger_level=ToolDangerLevel.safe,
            wait_for_input=False,
            persist_history_on_stop=False,
            interactive=False,
            approval_required=False,
        )
        self._active[session_id] = loop
        self._subagent_names[session_id] = "taskagent"
        try:
            self._subscribe_child_output(session_id, loop, "taskagent")
            self._queue_subagent_update(session_id, "taskagent", status_override="running", interactive=False)
            task = asyncio.create_task(
                self._run_subagent_observed(loop, prompt, loop.user_character_name, "direct"),
                name=f"taskagent-{session_id[:16]}",
            )
            self._active_task[session_id] = task
            # SP-5 D4：启动 per-subagent 事件驱动 waiter
            self._waiter_tasks[session_id] = asyncio.create_task(
                self._subagent_waiter(session_id, loop),
                name=f"subagent-waiter-{session_id[:16]}",
            )
        except BaseException as original:
            try:
                self._rollback_startup(session_id, loop)
                self._queue_subagent_update(session_id, loop.current_character_agent)
            except BaseException as cleanup_error:
                raise BaseExceptionGroup("Child startup and rollback failed", [original, cleanup_error]) from None
            raise

        logger.info(
            "Taskagent started | parent=%s session=%s model=%s tools=%d",
            self._parent_session_id, session_id, ctx.llm_profile.model,
            len(loop.get_effective_visible_tool_names()),
        )

    async def stop_taskagent(self, session_id: str) -> SubAgentStopResult:
        """强制停止 taskagent — 不保存历史。"""
        if session_id in self._starting:
            return SubAgentStopResult(
                success=False,
                session_id=session_id,
                error="Task-agent is still starting. Please wait for startup to finish.",
            )
        sub = self._active.get(session_id)
        if sub is None:
            return SubAgentStopResult(
                success=False,
                session_id=session_id,
                error="Task-agent not found.",
            )

        if sub.completed:
            return SubAgentStopResult(
                success=False,
                session_id=session_id,
                error="Task-agent already completed.",
            )

        sub.freeze_inputs()
        sub.stop()
        task = self._active_task.get(session_id)
        if task is not None and not task.done():
            await task
        await sub.flush_inbox()

        self._active.pop(session_id, None)
        self._active_task.pop(session_id, None)
        self._subagent_names.pop(session_id, None)
        waiter = self._waiter_tasks.pop(session_id, None)
        if waiter is not None and not waiter.done():
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
        self._unsubscribe_child_output(session_id, sub)

        logger.info("Taskagent stopped | session=%s", session_id)

        # 推送 terminated 状态到前端
        self._queue_subagent_update(
            session_id,
            "taskagent",
            {"role": "terminated", "content": "task-agent stopped"},
            status_override="terminated",
            interactive=False,
        )

        return SubAgentStopResult(
            success=True,
            session_id=session_id,
        )

    # ── 交互 ────────────────────────────────────────────────────────

    def _drain_outbox(self, sub: AgentLoop) -> list[str]:
        """将反馈作为显式交付返回给调用方并确认一次。"""
        items = sub.get_pending_feedback()
        if not items:
            return []
        sub.mark_feedback_delivered([item.sequence for item in items])
        return [item.text for item in items]

    def enqueue_user_input(
        self,
        session_id: str,
        message: QueuedMessage
        ) -> int:
        sub = self._active.get(session_id)
        if sub is None:
            raise LookupError(f"Sub-agent does not exist: {session_id}")
        if sub.completed or sub.terminated or sub.inbox.frozen:
            raise ApplicationStoppingError(f"Sub-agent no longer accepts input: {session_id}")
        return sub.input_terminal.publish(build_inbox_input(
            parse_content_blocks(message.content),
            character_name=message.character_name or USER_CHARACTER_NAME,
            from_parent=message.source != "user",
        ))

    def user_direct_unavailable_reason(self, session_id: str) -> str | None:
        if session_id in self._starting:
            return "Sub-Agent is still starting."
        sub = self._active.get(session_id)
        if sub is None:
            return "Sub-Agent is no longer available in this parent session."
        if not sub.interactive:
            return "Task Agents do not accept direct user input."
        if sub.completed or sub.terminated or sub.inbox.frozen:
            return "Sub-Agent no longer accepts input."
        return None

    async def chat_user_direct(
        self,
        session_id: str,
        message: list[FormalBlock],
        co_recipients: list[str] | None = None
        ) -> SubAgentChatResult:
        """最终用户直接向子会话发送消息。"""
        reason = self.user_direct_unavailable_reason(session_id)
        if reason is not None:
            return SubAgentChatResult(
                success=False,
                session_id=session_id,
                error=reason,
            )
        sub = self._active[session_id]
        wrapped = format_user_message_blocks("User", "user_direct", message, co_recipients)
        sub.input_terminal.publish(build_inbox_input(
            wrapped, character_name=USER_CHARACTER_NAME, from_parent=False,
        ))
        return SubAgentChatResult(success=True, session_id=session_id)

    async def chat(
        self,
        session_id: str,
        message: str,
        user_name: str,
        message_type: str,
        co_recipients: list[str] | None = None
        ) -> SubAgentChatResult:
        """父 Agent 向子 Agent 发送消息。"""
        if session_id in self._starting:
            return SubAgentChatResult(
                success=False,
                session_id=session_id,
                error="Sub-agent is still starting. Please wait for startup to finish.",
            )
        sub = self._active.get(session_id)
        if sub is None:
            return SubAgentChatResult(
                success=False,
                session_id=session_id,
                error="Sub-agent not found (may have been stopped or completed).",
            )
        # 硬拦截：本轮响应尚未完成时禁止 chat（防止父 Agent 疯狂催促）
        if sub.round_active:
            return SubAgentChatResult(
                success=False,
                session_id=session_id,
                error="Sub-agent is still generating its current response. Wait for [subagent-result] before calling chat_subagent.",
            )
        # 先收取子 Agent 的反馈；如果还有未送达的反馈，让父 Agent 先查看，不要急于发新消息
        outbox = self._drain_outbox(sub)
        if outbox:
            return SubAgentChatResult(
                success=False,
                session_id=session_id,
                feedback=outbox,
                note="Sub-agent has already produced feedback that you have not yet received. Please review the feedback first, then decide whether and how to reply via chat_subagent.",
            )
        # 没有未送达反馈，正常发送
        character_name = self._require_agent_loop().current_character_agent
        content = format_user_message(user_name, message_type, message, co_recipients)
        sub.input_terminal.publish(build_inbox_input(
            content,
            character_name=character_name if message_type != "user_direct" else USER_CHARACTER_NAME,
            from_parent=message_type != "user_direct",
        ))
        return SubAgentChatResult(success=True, session_id=session_id)

    async def approve(
        self,
        session_id: str,
        decisions: list[Decision]
        ) -> SubAgentApprovalResult:
        """审批子 Agent 的工具调用。"""
        if session_id in self._starting:
            return SubAgentApprovalResult(
                success=False,
                session_id=session_id,
                error="Sub-agent is still starting. Please wait for startup to finish.",
            )
        sub = self._active.get(session_id)
        if sub is None:
            return SubAgentApprovalResult(
                success=False,
                session_id=session_id,
                error="Sub-agent not found (may have been stopped or completed).",
            )
        results = sub.approve_tools(decisions)
        # 审批后顺手收集一次 outbox
        outbox = self._drain_outbox(sub)
        return SubAgentApprovalResult(
            success=True,
            session_id=session_id,
            processed=len(results),
            results=results,
            feedback=outbox,
        )

    async def stop(self, session_id: str) -> SubAgentStopResult:
        """先停止并等待子Agent任务，再刷新Inbox并保存普通子Agent历史。"""
        if session_id in self._starting:
            return SubAgentStopResult(
                success=False,
                session_id=session_id,
                error="Sub-agent is still starting. Please wait for startup to finish.",
            )
        sub = self._active.get(session_id)
        if sub is None:
            return SubAgentStopResult(success=False, session_id=session_id, error="Sub-agent not found.")
        if sub.completed:
            return SubAgentStopResult(success=False, session_id=session_id, error="Sub-agent has already completed.")

        name = self._subagent_names.get(session_id, "")
        session_path = self._history_path(session_id)
        history_logical_path = f"ws:{SUBAGENT_TEMP_DIR_NAME}/{session_id}{SUBAGENT_HISTORY_SUFFIX}"
        sub.freeze_inputs()
        sub.stop()
        task = self._active_task.get(session_id)
        if task is not None and not task.done():
            await task
        await sub.flush_inbox(history_path=session_path)

        self._active.pop(session_id, None)
        self._active_task.pop(session_id, None)
        waiter = self._waiter_tasks.pop(session_id, None)
        if waiter is not None and not waiter.done():
            waiter.cancel()
            await asyncio.gather(waiter, return_exceptions=True)
        self._subagent_names.pop(session_id, None)
        self._unsubscribe_child_output(session_id, sub)

        logger.info("Subagent stopped | session=%s path=%s", session_id, history_logical_path)
        self._queue_subagent_update(
            session_id, name,
            {"role": "terminated", "content": "sub-agent stopped"},
            status_override="terminated",
        )
        return SubAgentStopResult(
            success=True,
            session_id=session_id,
            session_path=history_logical_path,
        )

    # ── 生命周期 ────────────────────────────────────────────────────

    def interrupt(self) -> None:
        self._interrupted = True

    def resume(self) -> None:
        self._interrupted = False

    def get_snapshot(self, publication_sequence: int) -> SubAgentSnapshotResponse:
        """返回所有活跃子会话的快照（供前端刷新时拉取）。"""
        snapshots: dict[str, SubAgentSnapshot] = {}
        for session_id, sub in self._active.items():
            feedback = [
                entry
                for index, message in enumerate(sub.history.iter_messages())
                for entry in _history_feedback(message, history_index=index, separate_reasoning=True)
            ]
            status = (
                SubAgentStatus.completed if sub.completed
                else SubAgentStatus.terminated if sub.terminated
                else SubAgentStatus.running
            )
            snapshots[session_id] = SubAgentSnapshot(
                session_id=session_id,
                name=self._subagent_names.get(session_id, ""),
                status=status,
                feedback=feedback,
                pending_approvals=sub.pending_approvals_info,
                interactive=sub.interactive,
                reply_wait=sub.reply_wait,
            )
        return SubAgentSnapshotResponse(
            session_id=self._parent_session_id,
            publication_sequence=publication_sequence,
            subagents=snapshots,
        )

    def freeze_inputs(self) -> None:
        self._shutting_down = True
        for sub in self._active.values():
            sub.freeze_inputs()

    async def stop_rounds(self) -> None:
        """先请求所有子Agent收尾，再等待其真实运行任务结束。"""
        tasks: list[asyncio.Task[Any]] = []
        for sub in tuple(self._active.values()):
            sub.stop()
        for task in self._active_task.values():
            if not task.done():
                tasks.append(task)
        if tasks:
            await asyncio.gather(*tasks)
        waiters = tuple(self._waiter_tasks.values())
        for waiter in waiters:
            if not waiter.done():
                waiter.cancel()
        if waiters:
            await asyncio.gather(*waiters, return_exceptions=True)
        self._waiter_tasks.clear()

    async def flush_inputs(self) -> None:
        """运行任务完全结束后，提交普通子Agent Inbox并保存历史。"""
        for session_id, sub in tuple(self._active.items()):
            await sub.flush_inbox(
                history_path=(
                    self._history_path(session_id) if sub.persists_history_on_stop else None
                ),
            )

    async def transfer_shutdown_feedback(self) -> None:
        """把已生成但尚未交接的反馈一次性交给父会话关闭批次。"""
        items: list[SubAgentFeedbackDelivery] = []
        for sub in self._active.values():
            items.extend(sub.get_pending_feedback())
        if items:
            self._session_manager.accept_shutdown_feedback(self._parent_session_id, items)

    async def shutdown(self) -> None:
        """冻结输入、等待任务、刷新历史并完成反馈交接。"""
        self.freeze_inputs()

        startup_tasks = tuple(self._startup_tasks.values())
        for task in startup_tasks:
            if not task.done():
                task.cancel()
        if startup_tasks:
            await asyncio.gather(*startup_tasks, return_exceptions=True)
        self._starting.clear()

        await self.stop_rounds()
        await self.flush_inputs()
        await self.transfer_shutdown_feedback()
        self._unsubscribe_all_child_output()

        await self._notifications.cancel_and_wait(timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)
        self._pending_updates.clear()
        logger.info("Subagent context shutdown | parent=%s active=%d", self._parent_session_id, len(self._active))

    # ── 内部 ────────────────────────────────────────────────────────
    def _queue_subagent_update(
        self,
        session_id: str,
        name: str,
        event: SubAgentFeedback | dict[str, Any] | None = None,
        *,
        status_override: str | None = None,
        interactive: bool | None = None,
    ) -> None:
        if self._shutting_down:
            return
        try:
            sub = self._active.get(session_id)
            if interactive is None:
                interactive = sub.interactive if sub is not None else True
            status = (
                SubAgentStatus(status_override) if status_override is not None
                else SubAgentStatus.completed if sub is not None and sub.completed
                else SubAgentStatus.terminated if sub is None or sub.terminated
                else SubAgentStatus.running
            )
            feedback = [] if event is None else [
                event if isinstance(event, SubAgentFeedback) else SubAgentFeedback.model_validate(event)
            ]
            update = SubAgentUpdate(
                session_id=session_id,
                name=name,
                status=status,
                feedback=feedback,
                pending_approvals=sub.pending_approvals_info if sub is not None else [],
                removed=sub is None,
                interactive=interactive,
                publication_sequence=self._next_publication_sequence(),
                reply_wait=sub.reply_wait if sub is not None else None,
            )
            ws = get_subagent_update_socket(self._parent_session_id)
            if self._pending_updates and self._pending_updates[0][0] is not ws:
                self._pending_updates.clear()
            if ws is None:
                return
            self._pending_updates.append((ws, update.model_copy(deep=True)))
            if self._notification_drain is None:
                self._notification_drain = self._notifications.create(
                    self._drain_subagent_updates(), name=f"child-notifications:{self._parent_session_id}",
                )
        except Exception as error:
            raise SubAgentPresentationError("Child update registration failed") from error

    def _publish_initial_prompt(
        self, sub: AgentLoop, initial_prompt: str, user_name: str, message_type: str,
    ) -> None:
        initial_character_name = (
            USER_CHARACTER_NAME if message_type == "user_direct"
            else (sub.parent_character_agent or DEFAULT_MAIN_AGENT_CHARACTER_NAME)
        )
        event = InboxMessageInput(
            content=text_content_blocks(format_user_message(user_name, message_type, initial_prompt)),
            character_name=initial_character_name,
            from_parent=message_type != "user_direct",
        )
        sub.input_terminal.publish(event)

    async def _run_subagent_observed(
        self, sub: AgentLoop, initial_prompt: str, user_name: str, message_type: str,
    ) -> None:
        try:
            self._publish_initial_prompt(sub, initial_prompt, user_name, message_type)
            await sub.run()
        except SubAgentPresentationError as error:
            self._on_failure(error)
        except BaseExceptionGroup as error:
            presentation, remaining = error.split(SubAgentPresentationError)
            if presentation is None:
                raise
            self._on_failure(error)
            if remaining is not None:
                cancelled, other = remaining.split(asyncio.CancelledError)
                if other is None:
                    raise asyncio.CancelledError from cancelled
                raise remaining

    async def _run_startup(
        self,
        session_id: str,
        startup: Coroutine[Any, Any, None],
        *,
        task_name: str
        ) -> None:
        """在可取消的独立任务中运行一次启动流程。"""
        task = asyncio.create_task(startup, name=task_name)
        self._startup_tasks[session_id] = task
        try:
            await task
        finally:
            if self._startup_tasks.get(session_id) is task:
                self._startup_tasks.pop(session_id, None)

    def _rollback_startup(
        self,
        session_id: str,
        loop: AgentLoop
        ) -> None:
        """回滚已经提交但尚未完成的子Agent启动。"""
        if self._active.get(session_id) is loop:
            self._active.pop(session_id, None)
        if self._subagent_names.get(session_id) == loop.current_character_agent:
            self._subagent_names.pop(session_id, None)

        task = self._active_task.pop(session_id, None)
        if task is not None and not task.done():
            task.cancel()
        waiter = self._waiter_tasks.pop(session_id, None)
        if waiter is not None and not waiter.done():
            waiter.cancel()
        self._unsubscribe_child_output(session_id, loop)
        loop.stop()

    def _observe_startup_presentation_failure(self, error: BaseException) -> None:
        if isinstance(error, SubAgentPresentationError) or (
            isinstance(error, BaseExceptionGroup) and error.subgroup(SubAgentPresentationError) is not None
        ):
            self._on_failure(error)

    def _notify_start_failure(
        self,
        session_id: str,
        name: str,
        error: str
        ) -> None:
        """向前端报告启动失败。"""
        self._queue_subagent_update(
            session_id,
            name,
            {"role": "error", "content": error},
            status_override="terminated",
        )

    async def _start_subagent(
        self,
        session_id: str,
        name: str,
        profile: CharacterProfile,
        initial_prompt: str,
        user_name: str,
        message_type: str,
        history_path: str | None = None
        ) -> None:
        """创建普通子 Agent（统一 AgentLoop 配置）并以 asyncio.Task 启动。

        历史文件与前端回放事件先在未提交状态中准备；只有全部准备成功后，
        才将实例登记为 active。登记后若启动阶段失败，则统一回滚运行态对象。
        """
        parent_loop = self._require_agent_loop()
        await parent_loop.loop.app.get_system(IHistoryPersistenceSystem).wait_if_paused()
        parent_ctx = parent_loop.loop.app.get_system(IRuntimeSystem).context
        ctx = build_subagent_context(
            profile, parent_ctx, parent_loop.loop.app.get_system(ILLMProfileStore),
        )

        loop = AgentLoop(
            parent_loop.loop.app,
            session_id,
            subagent_context=ctx,
            parent_session_id=self._parent_session_id,
            parent_character_agent=parent_loop.current_character_agent,
            name=name,
            prompt_mode="child",
            wait_for_input=True,
            persist_history_on_stop=True,
            interactive=True,
            approval_required=True,
        )

        history_events: list[SubAgentFeedback] = []
        if history_path:
            from util.history_storage import load_history_file

            path = Path(history_path)
            loaded_history = load_history_file(path, resource_session_id=self._parent_session_id)
            loaded_history.remove_unpaired_tool_calls()
            loop.load_history(loaded_history)

            history_events = [
                entry
                for index, message in enumerate(loop.history.iter_messages())
                for entry in _history_feedback(message, history_index=index, separate_reasoning=False)
            ]
            logger.info(
                "Subagent history loaded | session=%s entries=%d",
                session_id, loop.history.count,
            )

        self._active[session_id] = loop
        self._subagent_names[session_id] = name
        try:
            self._subscribe_child_output(session_id, loop, name)
            self._queue_subagent_update(session_id, name, status_override="running")
            for event in history_events:
                self._queue_subagent_update(session_id, name, event)

            task = asyncio.create_task(
                self._run_subagent_observed(loop, initial_prompt, user_name, message_type),
                name=f"subagent-{session_id[:16]}",
            )
            self._active_task[session_id] = task
            # SP-5 D4：启动 per-subagent 事件驱动 waiter
            self._waiter_tasks[session_id] = asyncio.create_task(
                self._subagent_waiter(session_id, loop),
                name=f"subagent-waiter-{session_id[:16]}",
            )
        except BaseException as original:
            try:
                self._rollback_startup(session_id, loop)
                self._queue_subagent_update(session_id, loop.current_character_agent)
            except BaseException as cleanup_error:
                raise BaseExceptionGroup("Child startup and rollback failed", [original, cleanup_error]) from None
            raise

        logger.info(
            "Subagent started | parent=%s session=%s model=%s tools=%d",
            self._parent_session_id, session_id, ctx.llm_profile.model,
            len(loop.get_effective_visible_tool_names()),
        )

    def _get_agent_loop(self) -> IMainSessionLoop | None:
        """只从SessionManager取得当前仍存在的真实父会话Loop。"""
        return self._session_manager.get_loop(self._parent_session_id)

    def _require_agent_loop(self) -> IMainSessionLoop:
        loop = self._get_agent_loop()
        if loop is None:
            raise LookupError(
                f"Parent session does not exist: {self._parent_session_id}"
            )
        return loop

    # ── SP-5 D4：事件驱动子→主投递 ──────────────────────────────────

    async def _subagent_waiter(
        self,
        session_id: str,
        sub: AgentLoop
        ) -> None:
        """per-subagent 事件驱动 waiter：outbox/pending 变化时即时投递父队列。

        R1 修复：循环头 while True，body 内 flush 先于 break-check——
        taskagent 正常完成时 outbox.append→completed 之间无 await，waiter 唤醒
        时 completed=True，若 break-check 在 flush 之前则最终 outbox 永久丢失。
        """
        try:
            while True:
                await sub.feedback_event.wait()
                sub.feedback_event.clear()
                if self._shutting_down:
                    break
                # 正常运行期间才把反馈投递到父队列；关闭阶段由专用交接处理。
                await self._flush_subagent_message(session_id, sub)
                if sub.completed or sub.terminated:
                    if not sub.wait_for_input and sub.completed:
                        await sub.flush_inbox()
                        self._cleanup_taskagent(session_id)
                    self._waiter_tasks.pop(session_id, None)
                    break
        except asyncio.CancelledError:
            raise

    async def _flush_subagent_message(
        self,
        session_id: str,
        sub: AgentLoop
        ) -> None:
        """收集单个子 Agent 的 outbox + pending 快照，格式化为 [subagent-result] 并 push 父队列。"""
        feedback = sub.get_pending_feedback()
        pending = sub.pending_approvals_info
        if not feedback and not pending:
            return
        parts: list[str] = []
        parts.append(f"session_id: {session_id}")
        if feedback:
            merged = SUB_MESSAGE_SEPARATOR.join(item.text for item in feedback)
            parts.append(f"feedback:\n  {merged}")
        if pending:
            parts.append("pending_approvals:")
            for p in pending:
                parts.append(f"  - tool_call_id: {p.tool_call_id}")
                parts.append(f"    tool_name: {p.tool_name}")
                parts.append(f"    arguments: {json.dumps(p.arguments, ensure_ascii=False)}")
        full_message = read_template("subagent/result_message.txt") + "\n\n" + "\n".join(parts)
        try:
            loop = self._session_manager.ensure_session_loop(self._parent_session_id, writable=True)
        except SessionAccessError as error:
            logger.warning(
                "Cannot flush subagent message: parent access refused | parent=%s session=%s code=%s",
                self._parent_session_id, session_id, error.code,
            )
            return
        if loop.loop.message_queue is None:
            logger.warning("Cannot flush subagent message: parent queue unavailable | session=%s", session_id)
            return
        loop.loop.input_terminal.publish(build_queued_input(
            full_message, character_name=SYSTEM_CHARACTER_NAME, source="subagent",
        ))
        if feedback:
            sub.mark_feedback_delivered([item.sequence for item in feedback])
        logger.debug("Subagent result pushed to parent queue | parent=%s session=%s", self._parent_session_id, session_id)

    def _cleanup_taskagent(self, session_id: str) -> None:
        """清理已完成的 taskagent。"""
        loop = self._active.pop(session_id, None)
        task = self._active_task.pop(session_id, None)
        if task and not task.done():
            task.cancel()
        self._subagent_names.pop(session_id, None)
        self._unsubscribe_child_output(session_id, loop)
        logger.info("Taskagent cleaned up | session=%s", session_id)

    @staticmethod
    def _history_path(session_id: str) -> Path:
        """普通子Agent历史的临时 easysave 路径。"""
        from system.application import Application
        ctx = Application.current().get_system(IRuntimeSystem).context
        directory = ctx.agentspace / SUBAGENT_TEMP_DIR_NAME
        Application.current().get_system(IFileSystem).mkdir(directory, parents=True, exist_ok=True)
        return directory / f"{session_id}{SUBAGENT_HISTORY_SUFFIX}"


class SubAgentOrchestrator(ISubAgentOrchestrator):
    """按主会话管理多个子Agent上下文，并拥有其全部后台任务。"""

    def __init__(self) -> None:
        super().__init__(dependencies=(
            ISessionManager, IApprovalSystem, IFrontendSink,
            IToolRegistry, ICronRouter, IAgentspaceService,
            ISandbox, ILLMProfileStore, IModalityCapabilitySystem, IFileSystem,
        ))
        self._session_manager: ISessionManager | None = None
        self._contexts: dict[str, _OrchestratorContext] = {}
        self._publication_sequence = 0
        self._background_tasks: set[asyncio.Task[Any]] = set()
        self._frozen = False

    async def virtual_awake(self) -> None:
        self._session_manager = self.get_system(ISessionManager)

    async def virtual_prepare_shutdown(self) -> None:
        await self.shutdown_all()
        if self._background_tasks:
            await asyncio.gather(*tuple(self._background_tasks))
        self._session_manager = None

    @property
    def session_manager(self) -> ISessionManager:
        if self._session_manager is None:
            raise LifecycleFailure("SubAgentOrchestrator has not been awakened")
        return self._session_manager

    def _track_background(self, task: asyncio.Task[Any]) -> None:
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    def _create_background(
        self,
        coro: Coroutine[Any, Any, Any],
        *,
        name: str
        ) -> asyncio.Task[Any]:
        if self._frozen:
            coro.close()
            raise ApplicationStoppingError("SubAgentOrchestrator has frozen input")
        task = asyncio.create_task(coro, name=name)
        self._track_background(task)
        return task

    def _get_context(self, parent_session_id: str) -> _OrchestratorContext:
        if self._frozen:
            raise ApplicationStoppingError("SubAgentOrchestrator has frozen input")
        if not self.session_manager.exists(parent_session_id):
            raise LookupError(f"Parent session does not exist: {parent_session_id}")
        context = self._contexts.get(parent_session_id)
        if context is None:
            context = _OrchestratorContext(
                parent_session_id, self.session_manager, self._next_publication_sequence,
                lambda error: self.runtime.record_failure(error),
            )
            self._contexts[parent_session_id] = context
        return context

    # ── 公共代理方法 ─────────────────────────────────────────────────

    async def launch(
        self,
        parent_session_id: str,
        name: str,
        profile: CharacterProfile,
        initial_prompt: str,
        user_name: str,
        message_type: str,
        history_path: str | None = None
        ) -> SubAgentLaunchResult:
        return await self._get_context(parent_session_id).launch(
            name=name,
            profile=profile,
            initial_prompt=initial_prompt,
            user_name=user_name,
            message_type=message_type,
            parent_session_id=parent_session_id,
            history_path=history_path,
        )

    def user_direct_unavailable_reason(
        self, parent_session_id: str, session_id: str,
    ) -> str | None:
        if self._frozen:
            return "Sub-Agent input is shutting down."
        context = self._contexts.get(parent_session_id)
        if context is None:
            return "Sub-Agent is not available in this parent session."
        return context.user_direct_unavailable_reason(session_id)

    async def chat_user_direct(
        self,
        parent_session_id: str,
        session_id: str,
        message: list[FormalBlock],
        co_recipients: list[str] | None = None
        ) -> SubAgentChatResult:
        return await self._get_context(parent_session_id).chat_user_direct(session_id, message, co_recipients)

    async def chat(
        self,
        parent_session_id: str,
        session_id: str,
        message: str,
        user_name: str,
        message_type: str,
        co_recipients: list[str] | None = None
        ) -> SubAgentChatResult:
        return await self._get_context(parent_session_id).chat(session_id, message, user_name, message_type, co_recipients)

    async def approve(
        self,
        parent_session_id: str,
        session_id: str,
        decisions: list[Decision]
        ) -> SubAgentApprovalResult:
        return await self._get_context(parent_session_id).approve(session_id, decisions)

    async def stop(
        self,
        parent_session_id: str,
        session_id: str
        ) -> SubAgentStopResult:
        return await self._get_context(parent_session_id).stop(session_id)

    async def launch_taskagent(
        self,
        parent_session_id: str,
        prompt: str,
        profile: LLMProfile
        ) -> SubAgentLaunchResult:
        return await self._get_context(parent_session_id).launch_taskagent(
            parent_session_id, prompt, profile
        )

    async def stop_taskagent(
        self,
        parent_session_id: str,
        session_id: str
        ) -> SubAgentStopResult:
        return await self._get_context(parent_session_id).stop_taskagent(session_id)

    def interrupt(self, parent_session_id: str) -> None:
        self._get_context(parent_session_id).interrupt()

    def resume(self, parent_session_id: str) -> None:
        self._get_context(parent_session_id).resume()

    def _next_publication_sequence(self) -> int:
        if self._publication_sequence == SUBAGENT_DISPLAY_MAX_COUNTER:
            raise OverflowError("Child display sequence exhausted")
        self._publication_sequence += 1
        return self._publication_sequence

    def get_snapshot(self, parent_session_id: str) -> SubAgentSnapshotResponse:
        sequence = self._publication_sequence
        ctx = self._contexts.get(parent_session_id)
        if ctx is None:
            return SubAgentSnapshotResponse(session_id=parent_session_id, publication_sequence=sequence)
        return ctx.get_snapshot(sequence)

    def enqueue_user_input(
        self,
        parent_session_id: str,
        session_id: str,
        message: QueuedMessage
        ) -> int:
        return self._get_context(parent_session_id).enqueue_user_input(session_id, message)

    def freeze_inputs(self) -> None:
        self._frozen = True
        for context in self._contexts.values():
            context.freeze_inputs()

    async def stop_rounds(self) -> None:
        self.freeze_inputs()
        await asyncio.gather(*(context.stop_rounds() for context in self._contexts.values()))

    async def flush_inputs(self):
        await asyncio.gather(*(context.flush_inputs() for context in self._contexts.values()))

    async def transfer_shutdown_feedback(self) -> None:
        await asyncio.gather(*(context.transfer_shutdown_feedback() for context in self._contexts.values()))

    async def shutdown_all(self) -> None:
        """按冻结→停止→刷新→反馈交接顺序关闭所有上下文。"""
        self.freeze_inputs()
        contexts = tuple(self._contexts.values())
        await asyncio.gather(*(context.shutdown() for context in contexts))
        self._contexts.clear()

    async def shutdown(self, parent_session_id: str) -> None:
        """关闭指定父会话的所有子Agent并清理上下文。"""
        context = self._contexts.pop(parent_session_id, None)
        if context is not None:
            await context.shutdown()
