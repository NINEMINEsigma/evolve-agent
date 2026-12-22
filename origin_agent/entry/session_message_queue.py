"""主会话输入队列：先同步登记投递记录，再通过主loop唤醒消费者。"""

from __future__ import annotations

from interface.runtime_system import IRuntimeSystem

import asyncio
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from entity.constant import (
    ApplicationState, DYNAMIC_ENDPOINT_SOURCE, SYSTEM_CHARACTER_NAME,
    SYSTEM_QUIESCE_TIMEOUT_SECONDS,
)
from entity.puretype import (
    InputDelivery, GoalExecutionTicket, MainSessionActivityPhase, MainSessionActivitySource,
    MessageContent, ShutdownInputReport, LoopContinuationState,
)
from entity.puretype_after import ContinuationInput, QueuedMessageInput
from entry.input_delivery import InputDeliveryBuffer, ToolInputReservation
from entry.input_routing import blocks_tool_input, dynamic_endpoint_target
from entry.input_terminal import build_queued_input
from entity.constant.session_goals import GOAL_MESSAGE_SOURCE
from interface.history_persistence import IHistoryPersistenceSystem
from interface.session_manager import ISessionManager
from entity.error import ApplicationStoppingError, LifecycleFailure

if TYPE_CHECKING:
    from entry.base_agent_loop import IMainSessionLoop


_QUEUE_ACTIVITY_SOURCES: dict[str, MainSessionActivitySource] = {
    "ws": MainSessionActivitySource.user_message,
    DYNAMIC_ENDPOINT_SOURCE: MainSessionActivitySource.dynamic_endpoint,
    "subagent": MainSessionActivitySource.subagent_feedback,
    "cron": MainSessionActivitySource.cron,
    GOAL_MESSAGE_SOURCE: MainSessionActivitySource.goal_continue,
}


def activity_source_for_items(items: list[QueuedMessageInput]) -> MainSessionActivitySource:
    sources = {_QUEUE_ACTIVITY_SOURCES.get(item.message.source, MainSessionActivitySource.other) for item in items}
    if not sources:
        return MainSessionActivitySource.other
    return next(iter(sources)) if len(sources) == 1 else MainSessionActivitySource.mixed


class SessionMessageQueue:
    """InputDeliveryBuffer是唯一输入记录表；本类只持有消费任务与唤醒事件。"""

    def __init__(self, loop: IMainSessionLoop) -> None:
        self._loop = loop
        self._runtime = loop.loop.app.get_system(IRuntimeSystem)
        self._event_loop = self._runtime.loop
        self._input_buffer = InputDeliveryBuffer[QueuedMessageInput](self._runtime)
        self._wakeup = asyncio.Event()
        self._consumer_task: asyncio.Task[None] | None = None
        self._round_tasks: set[asyncio.Task[Any]] = set()
        self._tool_reservations: list[ToolInputReservation] = []
        self._stop_task: asyncio.Task[None] | None = None
        self._failures: list[BaseException] = []
        self._handoff_pending = False
        self._handoff_ready = asyncio.Event()
        self._handoff_ready.set()
        self._incoming_continuation: LoopContinuationState | None = None
        self._outgoing_continuation: LoopContinuationState | None = None
        self.last_known_sid = loop.loop.session_id

    def set_incoming_continuation(self, state: LoopContinuationState) -> None:
        if asyncio.get_running_loop() is not self._event_loop:
            raise LifecycleFailure("Continuation must be registered on its owning event loop")
        if not self._handoff_pending or self._incoming_continuation is not None:
            raise LifecycleFailure("Continuation requires an empty held replacement queue")
        if state.phase != "held":
            raise LifecycleFailure("A new continuation must be held")
        activity = self._loop.get_main_session_activity()
        if activity is None or activity.activity_id != state.activity_id:
            raise LifecycleFailure("Continuation activity does not belong to its target Loop")
        self._incoming_continuation = state

    def set_outgoing_continuation(self, state: LoopContinuationState) -> None:
        if asyncio.get_running_loop() is not self._event_loop:
            raise LifecycleFailure("Continuation must be registered on its owning event loop")
        if self._outgoing_continuation is not None or state.phase != "held":
            raise LifecycleFailure("A source queue can own only one pending handoff")
        self._outgoing_continuation = state

    def clear_outgoing_continuation(self, state: LoopContinuationState) -> None:
        if self._outgoing_continuation is state:
            self._outgoing_continuation = None

    def cancel_loop_continuations(self) -> bool:
        cancelled = False
        for state in (self._incoming_continuation, self._outgoing_continuation):
            if state is not None and state.phase in ("held", "ready", "running"):
                state.phase = "cancelled"
                cancelled = True
        if cancelled:
            self._event_loop.call_soon_threadsafe(self._wakeup.set)
        return cancelled

    def fail_outgoing_continuation(self) -> None:
        state = self._outgoing_continuation
        if state is not None and state.phase in ("held", "ready", "running"):
            state.phase = "failed"

    def has_loop_continuation(self) -> bool:
        return self._incoming_continuation is not None

    def claim_loop_continuation(self, state: LoopContinuationState) -> bool:
        if self._incoming_continuation is not state:
            raise LifecycleFailure("Cannot claim another continuation")
        if state.phase == "cancelled":
            return False
        if self._handoff_pending or state.phase != "ready":
            raise LifecycleFailure("Continuation can be claimed exactly once after handoff")
        state.phase = "running"
        return True

    def finish_loop_continuation(
        self, state: LoopContinuationState, *, failed: bool = False,
    ) -> bool:
        if self._incoming_continuation is not state:
            return False
        if state.phase not in ("cancelled", "failed"):
            state.phase = "failed" if failed else "finished"
        self._incoming_continuation = None
        self._loop.finish_main_session_activity(state.activity_id)
        return True

    def is_idle_for_background_input(self) -> bool:
        return (not self._input_buffer.frozen and not self._handoff_pending
                and not self.has_loop_continuation()
                and not self._input_buffer.uncommitted() and not self._round_tasks
                and not self._tool_reservations)

    def request_idle_check(self) -> None:
        self._loop.loop.app.get_system(ISessionManager).goals.request_idle_check(self.last_known_sid)

    def publish_if_idle(self, event: QueuedMessageInput) -> int | None:
        """Atomically register a background message event only when input is idle."""
        if asyncio.get_running_loop() is not self._event_loop:
            raise LifecycleFailure("Goal input must be accepted on its owning event loop")
        if not isinstance(event, QueuedMessageInput):
            raise LifecycleFailure("Main input queue accepts queued message events only")
        item = event.message
        if (item.source == GOAL_MESSAGE_SOURCE) != (item.goal_ticket is not None):
            raise LifecycleFailure("Goal input source and execution ticket must agree")
        if not self.is_idle_for_background_input():
            return None
        if not isinstance(item.content, (str, list)):
            raise LifecycleFailure("Queued message content must be a string or content blocks")
        sequence = self._input_buffer.accept_if_empty(event)
        if sequence is None:
            return None
        self._wake_on_loop()
        return sequence

    def try_accept_goal_message(
        self, ticket: GoalExecutionTicket, text: str, primary_agent_name: str,
    ) -> bool:
        """Atomically publish one goal continuation event while the input queue is idle."""
        if not self.is_idle_for_background_input():
            return False
        event = build_queued_input(
            text, character_name=SYSTEM_CHARACTER_NAME, source=GOAL_MESSAGE_SOURCE,
            response_characters=[primary_agent_name], goal_ticket=ticket,
        )
        try:
            return self.publish_if_idle(event) is not None
        except ApplicationStoppingError:
            return False

    def publish(self, event: QueuedMessageInput, *, ready: bool = True) -> int:
        if not isinstance(event, QueuedMessageInput):
            raise LifecycleFailure("Main input queue accepts queued message events only")
        item = event.message
        if (item.source == GOAL_MESSAGE_SOURCE) != (item.goal_ticket is not None):
            raise LifecycleFailure("Goal input source and execution ticket must agree")
        sequence = self._input_buffer.accept(event, ready=ready)
        try:
            self._event_loop.call_soon_threadsafe(self._wake_on_loop)
        except BaseException as error:
            # 已登记记录不能丢；唤醒失败进入失败关闭，由记录承担必要保存。
            self._runtime.record_failure(error)
            raise
        return sequence

    def mark_ready(self, sequence: int) -> None:
        self._input_buffer.mark_ready(sequence)
        self._event_loop.call_soon_threadsafe(self._wake_on_loop)

    def _wake_on_loop(self) -> None:
        if self._handoff_pending or self._input_buffer.frozen or self._runtime.state is not ApplicationState.RUNNING:
            return
        records = self._input_buffer.uncommitted()
        if records and not self.has_loop_continuation():
            activity = self._loop.loop.get_main_session_activity()
            if activity is None or activity.phase is MainSessionActivityPhase.queued:
                self._loop.loop.ensure_main_session_activity(activity_source_for_items([records[0].payload]))
        if self._consumer_task is None:
            self._consumer_task = asyncio.create_task(self._consume_loop(), name=f"input-consumer-{self.last_known_sid}")
            self._consumer_task.add_done_callback(self._consumer_done)
        self._wakeup.set()

    def _record_failure(self, error: BaseException) -> None:
        if not any(existing is error for existing in self._failures):
            self._failures.append(error)
        self._runtime.record_failure(error)

    def _consumer_done(self, task: asyncio.Task[None]) -> None:
        if self._consumer_task is task:
            self._consumer_task = None
        if task.cancelled():
            if not self._input_buffer.frozen:
                self._record_failure(LifecycleFailure("Input consumer cancelled without a stop request"))
        else:
            error = task.exception()
            if error is not None:
                self._record_failure(error)

    def _round_done(
        self,
        task: asyncio.Task[Any],
        reservation_id: str
        ) -> None:
        self._round_tasks.discard(task)
        self._input_buffer.release_reservation(reservation_id)
        if not task.cancelled():
            error = task.exception()
            if error is not None and not (
                isinstance(error, ApplicationStoppingError)
                and (self._input_buffer.frozen or self._runtime.state is not ApplicationState.RUNNING)
            ):
                self._record_failure(error)
        self.request_idle_check()

    def _continuation_done(
        self, task: asyncio.Task[None], state: LoopContinuationState,
    ) -> None:
        self._round_tasks.discard(task)
        if not task.cancelled():
            error = task.exception()
            if error is not None and not (
                isinstance(error, ApplicationStoppingError)
                and (self._input_buffer.frozen or self._runtime.state is not ApplicationState.RUNNING)
            ):
                self._record_failure(error)

    async def _wait_persistence(self) -> bool:
        try:
            await self._loop.loop.app.get_system(IHistoryPersistenceSystem).wait_if_paused()
        except ApplicationStoppingError:
            if self._input_buffer.frozen or self._runtime.state is not ApplicationState.RUNNING:
                return False
            raise
        return not self._input_buffer.frozen and self._runtime.state is ApplicationState.RUNNING

    async def _consume_loop(self) -> None:
        while not self._input_buffer.frozen and self._runtime.state is ApplicationState.RUNNING:
            if not await self._wait_persistence():
                return
            self._wakeup.clear()
            state = self._incoming_continuation
            if state is not None:
                if self._handoff_pending:
                    await self._wakeup.wait()
                    continue
                if state.phase not in ("ready", "cancelled"):
                    raise LifecycleFailure("Input consumer received an invalid continuation")
                # 创建与登记之间不让出执行权，关闭快照不会漏掉新任务。
                self.require_reply_admission()
                self._runtime.require_running()
                continuation_task = asyncio.create_task(
                    self._loop.input_terminal.dispatch(ContinuationInput(state=state)),
                    name=f"loop-continuation-{self.last_known_sid}",
                )
                self._round_tasks.add(continuation_task)
                continuation_task.add_done_callback(
                    lambda done, expected=state: self._continuation_done(done, expected),
                )
                primary_error: BaseException | None = None
                try:
                    try:
                        await asyncio.shield(continuation_task)
                    except ApplicationStoppingError:
                        if not self._input_buffer.frozen and self._runtime.state is ApplicationState.RUNNING:
                            raise
                        state.phase = "cancelled"
                    except asyncio.CancelledError as cancellation:
                        current = asyncio.current_task()
                        if current is not None and current.cancelling():
                            if not continuation_task.done() and not continuation_task.cancelling():
                                continuation_task.cancel()
                            try:
                                await asyncio.shield(continuation_task)
                            except asyncio.CancelledError:
                                if not continuation_task.cancelled():
                                    raise
                            except BaseException as cleanup_error:
                                raise BaseExceptionGroup(
                                    "Continuation cancellation and cleanup failed",
                                    [cancellation, cleanup_error],
                                ) from None
                            raise
                        if not continuation_task.cancelled():
                            raise
                        state.phase = "cancelled"
                except BaseException as error:
                    primary_error = error
                    raise
                finally:
                    # 二次取消可能打断等待；真实child仍由_round_tasks和停止协调者持有。
                    if continuation_task.done():
                        if continuation_task.cancelled():
                            state.phase = "cancelled"
                        failed = (
                            not continuation_task.cancelled()
                            and continuation_task.exception() is not None
                        )
                        settled = self.finish_loop_continuation(state, failed=failed)
                        try:
                            if (settled and self._runtime.state is ApplicationState.RUNNING
                                    and self._loop.is_current_session_loop()):
                                await self._loop.notify_round_done()
                        except BaseException as notification_error:
                            if primary_error is not None:
                                raise BaseExceptionGroup(
                                    "Continuation and final notification failed",
                                    [primary_error, notification_error],
                                ) from None
                            raise
                        finally:
                            if self._runtime.state is ApplicationState.RUNNING:
                                self.request_idle_check()
                continue
            reservation_id = uuid.uuid4().hex
            if not self._input_buffer.uncommitted():
                await self._wakeup.wait()
                continue
            task = asyncio.create_task(
                self._loop.consume_pending_round(reservation_id=reservation_id),
                name=f"input-round-{self.last_known_sid}",
            )
            self._round_tasks.add(task)
            task.add_done_callback(lambda done, key=reservation_id: self._round_done(done, key))
            try:
                consumed = await asyncio.shield(task)
            except ApplicationStoppingError:
                if not self._input_buffer.frozen and self._runtime.state is ApplicationState.RUNNING:
                    raise
                return
            except asyncio.CancelledError:
                current = asyncio.current_task()
                if current is not None and current.cancelling():
                    if not task.done() and not task.cancelling():
                        task.cancel()
                    raise
                # 用户仅中断子轮次，消费者保留；输入仍由记录表负责。
                if not task.cancelled():
                    raise
                consumed = True
            finally:
                if task.done():
                    self._input_buffer.release_reservation(reservation_id)
            if not consumed and not self._wakeup.is_set():
                await self._wakeup.wait()

    def require_reply_admission(self) -> None:
        if self._input_buffer.frozen:
            raise ApplicationStoppingError("Session replies have been closed")

    def hold_for_handoff(self) -> None:
        if self._consumer_task is not None:
            raise LifecycleFailure("A replacement queue must be held before consumption starts")
        self._handoff_pending = True
        self._handoff_ready.clear()

    async def wait_handoff(self) -> None:
        await self._handoff_ready.wait()

    async def transfer_after_round(self, target: SessionMessageQueue) -> None:
        self.mark_stopped()
        tasks: set[asyncio.Task[Any]] = set(self._round_tasks)
        if self._consumer_task is not None:
            tasks.add(self._consumer_task)
        if tasks:
            await asyncio.wait(tasks)
            for task in tasks:
                if not task.cancelled():
                    error = task.exception()
                    if error is not None and not isinstance(error, ApplicationStoppingError):
                        raise error
        if self._failures:
            raise BaseExceptionGroup("Cannot hand off a failed input queue", list(self._failures))
        self._input_buffer.transfer_to(target._input_buffer)

    def release_handoff(self) -> None:
        if not self._handoff_pending:
            raise LifecycleFailure("Queue handoff has already been released")
        self.require_reply_admission()
        self._runtime.require_running()
        state = self._incoming_continuation
        if state is not None:
            if state.phase == "held":
                state.phase = "ready"
            elif state.phase != "cancelled":
                raise LifecycleFailure("Cannot release an unsuccessful continuation")
        self._handoff_pending = False
        self._handoff_ready.set()
        self._wake_on_loop()
        self.request_idle_check()

    def abort_handoff(
        self, state: LoopContinuationState | None, *, failed: bool,
    ) -> bool:
        if state is not None and failed and state.phase != "cancelled":
            state.phase = "failed"
        self.freeze()
        settled = state is not None and self.finish_loop_continuation(state, failed=failed)
        self._handoff_pending = False
        self._handoff_ready.set()
        return settled

    def abort_tool_reservations(self) -> None:
        for reservation in self._tool_reservations:
            reservation.abort()
        self._tool_reservations.clear()

    def new_tool_reservation(self, *, character_name: str) -> ToolInputReservation:
        reservation = ToolInputReservation(
            self._input_buffer, uuid.uuid4().hex, character_name=character_name,
        )
        self._tool_reservations.append(reservation)
        return reservation

    def reserve_round_inputs(self, *, reservation_id: str) -> list[InputDelivery[QueuedMessageInput]]:
        return self._input_buffer.reserve_pending(
            reservation_id=reservation_id,
            isolate=lambda event: (
                blocks_tool_input(event.message) or dynamic_endpoint_target(event.message) is not None
            ),
        )

    def reserve_character_inputs(
        self, character_name: str, *, reservation_id: str,
    ) -> list[InputDelivery[QueuedMessageInput]]:
        return self._input_buffer.reserve_pending(
            reservation_id=reservation_id,
            stop_before=lambda event: blocks_tool_input(event.message),
            include=lambda event: dynamic_endpoint_target(event.message) == character_name,
        )

    def release_input_reservation(self, reservation_id: str) -> None:
        self._input_buffer.release_reservation(reservation_id)

    def mark_appended(
        self,
        delivery: InputDelivery[QueuedMessageInput],
        index: int
        ) -> None:
        self._input_buffer.mark_appended(delivery.sequence, index)

    def mark_persisted(self, items: list[InputDelivery[QueuedMessageInput]]) -> None:
        self._input_buffer.mark_persisted([item.sequence for item in items])

    def freeze(self) -> None:
        self.cancel_loop_continuations()
        self._input_buffer.freeze()
        self._event_loop.call_soon_threadsafe(self._wakeup.set)

    def freeze_inputs(self) -> None:
        self.freeze()

    def accept_shutdown_transfer(
        self,
        sequence: int,
        event: QueuedMessageInput
        ) -> None:
        if asyncio.get_running_loop() is not self._event_loop:
            raise LifecycleFailure("Shutdown transfer requires the owning event loop")
        self._input_buffer.accept_shutdown_transfer(sequence, event)

    def pending_deliveries(self) -> list[InputDelivery[QueuedMessageInput]]:
        return self._input_buffer.uncommitted()

    def shutdown_report(self) -> ShutdownInputReport:
        return self._input_buffer.shutdown_report()

    def reserve_shutdown(self) -> list[InputDelivery[QueuedMessageInput]]:
        if self._round_tasks or (self._consumer_task is not None and not self._consumer_task.done()):
            raise LifecycleFailure("Cannot collect shutdown inputs while consumer or rounds are active")
        return self._input_buffer.reserve_shutdown(reservation_id=uuid.uuid4().hex)

    def release_shutdown(self, items: list[InputDelivery[QueuedMessageInput]]) -> None:
        for item in items:
            if item.reservation_id is not None:
                self._input_buffer.release_reservation(item.reservation_id)

    @property
    def active_round_tasks(self) -> tuple[asyncio.Task[Any], ...]:
        return tuple(self._round_tasks)

    async def _stop_processing(self) -> None:
        tasks: set[asyncio.Task[Any]] = set(self._round_tasks)
        if self._consumer_task is not None:
            tasks.add(self._consumer_task)
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        pending: set[asyncio.Task[Any]] = set()
        if tasks:
            done, pending = await asyncio.wait(tasks, timeout=SYSTEM_QUIESCE_TIMEOUT_SECONDS)
            for task in done:
                if not task.cancelled():
                    error = task.exception()
                    if error is not None and not isinstance(error, ApplicationStoppingError):
                        self._record_failure(error)
            if pending:
                self._record_failure(LifecycleFailure("Session input tasks did not finish shutdown"))
        if not pending:
            state = self._incoming_continuation
            if state is not None:
                self.cancel_loop_continuations()
                settled = self.finish_loop_continuation(state)
                if (settled and self._runtime.state is ApplicationState.RUNNING
                        and self._loop.is_current_session_loop()):
                    try:
                        await self._loop.notify_round_done()
                    except BaseException as error:
                        self._record_failure(error)
        if self._failures:
            raise BaseExceptionGroup("Session input shutdown failed", list(self._failures))

    def _ensure_stop_task(self) -> asyncio.Task[None]:
        if asyncio.get_running_loop() is not self._event_loop:
            raise LifecycleFailure("Input stop must be requested on its owning event loop")
        if self._stop_task is None:
            self._stop_task = asyncio.create_task(self._stop_processing(), name=f"input-stop-{self.last_known_sid}")
            self._stop_task.add_done_callback(self._observe_stop)
        return self._stop_task

    async def stop_processing(self) -> None:
        self.freeze()
        await asyncio.shield(self._ensure_stop_task())

    def _observe_stop(self, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            self._record_failure(LifecycleFailure("Input shutdown coordination was cancelled"))
        else:
            error = task.exception()
            if error is not None:
                self._runtime.record_failure(error)

    def stop(self) -> None:
        """删除/终结入口只请求停止；实际等待由会话所有者负责。"""
        self.freeze()
        self._event_loop.call_soon_threadsafe(self._ensure_stop_task)

    def mark_stopped(self) -> None:
        """替换Loop不取消正在执行切换工具的回复，记录交接由SessionManager负责。"""
        self._input_buffer.freeze()
        self._event_loop.call_soon_threadsafe(self._wakeup.set)
