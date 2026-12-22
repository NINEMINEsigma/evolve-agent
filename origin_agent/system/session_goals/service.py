"""Session-owned TODOs, goals and continuation lifecycle state."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import TYPE_CHECKING
import uuid

from entity.constant import ApplicationState, SYSTEM_CHARACTER_NAME
from entity.constant.session_goals import (
    GOAL_CONTINUE_TEMPLATE, GOAL_RECOVERY_REASON,
    GOAL_SHUTDOWN_REASON, GOAL_TERMINATION_REASON, GOAL_TRANSFER_ABORT_REASON,
    GOAL_PROMPT_MAX_CHARS, GOAL_PROMPT_MAX_ITEMS, GOAL_PROMPT_TRUNCATION_MARKER,
)
from entity.error import (
    ApplicationStoppingError, LifecycleFailure, SessionGoalsPersistenceFailure,
    SessionGoalsRequestError, SessionGoalsStorageError,
)
from entity.puretype import ApprovalMode, ApprovalModeOutput, GoalExecutionTicket, SessionStatus
from entity.puretype.session_goals import (
    GoalCloseRequest, GoalContinuationHandoff, GoalContinuationTransfer,
    GoalDetailInfo, GoalDetailResponse, GoalJournalEntry, GoalJournalKind, GoalJournalPage,
    GoalLogRequest, GoalMutationGuard, GoalMutationReceipt, GoalPromptSnapshot,
    GoalRecoveryIndex, GoalStartRequest, GoalStatus, GoalSummary, GoalTodoSnapshot,
    GoalTodosPage, GoalTransferDeletionAuthorization, GoalTransferRecord, GoalTransferState,
    GoalUpdateRequest, SessionGoalRecord, SessionGoalsData, SessionGoalsPage,
    SessionGoalsSummary, SessionTodoItem, SessionTodosPage, SessionTodoView,
    TodoCreateInput, TodoMutationRequest, TodoStatus, TodoStatusCounts,
)
from system.templates import read_template
from .store import SessionGoalStore
from .validation import require_counter, validate_mutation_request, validate_page, validate_state

if TYPE_CHECKING:
    from entry.base_agent_loop import IMainSessionLoop
    from interface.approval_system import IApprovalSystem
    from interface.cron_router import ICronRouter
    from interface.runtime_system import IRuntimeSystem
    from interface.session_manager import ISessionManager


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _snapshot(todo: SessionTodoItem) -> GoalTodoSnapshot:
    return GoalTodoSnapshot(todo_id=todo.id, content=todo.content, status=todo.status, cancel_reason=todo.cancel_reason)


def _counts(items: Sequence[SessionTodoItem | GoalTodoSnapshot]) -> TodoStatusCounts:
    return TodoStatusCounts(
        pending=sum(item.status is TodoStatus.pending for item in items),
        in_progress=sum(item.status is TodoStatus.in_progress for item in items),
        completed=sum(item.status is TodoStatus.completed for item in items),
        cancelled=sum(item.status is TodoStatus.cancelled for item in items),
    )


class SessionGoalService:
    """Own all goal state on the Runtime event loop; never own another Agent loop."""

    def __init__(self, manager: ISessionManager, runtime: IRuntimeSystem,
                 cron: ICronRouter, approval: IApprovalSystem, store: SessionGoalStore) -> None:
        self._manager = manager
        self._runtime = runtime
        self._event_loop = runtime.loop
        self._cron = cron
        self._approval = approval
        self._store = store
        self._states: dict[str, SessionGoalsData] = {}
        self._transfers: dict[str, GoalTransferRecord] = {}
        self._generations: dict[str, int] = {}
        self._loops: dict[str, IMainSessionLoop] = {}
        self._checks: dict[str, asyncio.Handle] = {}
        self._terminations: dict[str, set[str]] = {}
        self._pending_handoffs: dict[str, GoalContinuationHandoff] = {}
        self._handoff_blocked: set[str] = set()
        self._failed_state_writes: dict[str, BaseException] = {}
        self._frozen = False
        self._initialized = False

    def _assert_owner(self) -> None:
        if asyncio.get_running_loop() is not self._event_loop:
            raise LifecycleFailure("Goal state requires its owning event loop")

    @staticmethod
    def _reject(message: str, code: str = "goal_invalid_request", revision: int | None = None) -> None:
        raise SessionGoalsRequestError(message, code=code, current_revision=revision)

    def _state(self, session_id: str, *, writable: bool = False) -> SessionGoalsData:
        self._assert_owner()
        if not session_id.strip():
            self._reject("A session ID is required for goal queries", "session_not_found")
        info = self._manager.get(session_id)
        if info is None or self._manager.is_session_deleting(session_id):
            self._reject("Session does not exist or is being deleted", "session_not_found")
        if session_id not in self._states:
            self._states[session_id] = self._store.load(session_id)
        data = self._states[session_id]
        if writable:
            self._runtime.require_running()
            if self._frozen:
                raise ApplicationStoppingError("Goal operations have been closed")
            if session_id in self._failed_state_writes:
                raise self._failed_state_writes[session_id]
            if info is not None and (info.status is SessionStatus.archived or data.continuation_session_id is not None):
                self._reject("Archived goal state is read-only", "session_archived")
            if self.is_terminating(session_id):
                self._reject("Session termination is in progress", "session_terminating")
            if session_id in self._handoff_blocked:
                self._reject("Goal continuation handoff is in progress", "session_rotating")
        return data

    def _save(self, candidate: SessionGoalsData) -> None:
        sid = candidate.session_id
        if sid in self._failed_state_writes:
            raise self._failed_state_writes[sid]
        try:
            self._store.save(candidate)
        except SessionGoalsPersistenceFailure as error:
            self.invalidate(sid)
            self._failed_state_writes[sid] = error
            self._runtime.record_failure(error)
            raise
        self._states[sid] = candidate

    def _save_transfer(self, candidate: GoalTransferRecord) -> None:
        try:
            self._store.save_transfer(candidate)
        except SessionGoalsPersistenceFailure as error:
            self._runtime.record_failure(error)
            raise
        self._transfers[candidate.id] = candidate

    @staticmethod
    def _record(data: SessionGoalsData, goal_id: str) -> SessionGoalRecord:
        for goal in data.goals:
            if goal.id == goal_id:
                return goal
        raise SessionGoalsRequestError("Goal does not exist", code="goal_not_found")

    @staticmethod
    def _linked(data: SessionGoalsData, goal: SessionGoalRecord) -> list[GoalTodoSnapshot]:
        if goal.status is not GoalStatus.running:
            return [item.model_copy(deep=True) for item in goal.final_todos]
        by_id = {item.id: item for item in data.todos}
        return [_snapshot(by_id[item_id]) for item_id in goal.todo_ids]

    @staticmethod
    def _journal(data: SessionGoalsData, kind: GoalJournalKind, actor: str, note: str,
                 *, goal_id: str | None = None, before: list[GoalTodoSnapshot] | None = None,
                 after: list[GoalTodoSnapshot] | None = None, before_title: str | None = None,
                 after_title: str | None = None, before_objective: str | None = None,
                 after_objective: str | None = None, before_order: list[str] | None = None,
                 after_order: list[str] | None = None) -> int:
        sequence = data.next_sequence
        data.journal.append(GoalJournalEntry(
            sequence=sequence, goal_id=goal_id, kind=kind, timestamp=_now(), actor=actor,
            note=note, before_todos=before or [], after_todos=after or [],
            before_title=before_title, after_title=after_title,
            before_objective=before_objective, after_objective=after_objective,
            before_order=before_order or [], after_order=after_order or [],
        ))
        data.next_sequence += 1
        data.revision += 1
        return sequence

    @staticmethod
    def _receipt(data: SessionGoalsData, *, changed: bool, goal_id: str | None = None,
                 created_ids: dict[str, str] | None = None, changed_ids: list[str] | None = None,
                 approval_mode: ApprovalMode | None = None) -> GoalMutationReceipt:
        goal = next((item for item in data.goals if item.id == goal_id), None)
        return GoalMutationReceipt(
            session_id=data.session_id, revision=data.revision, changed=changed,
            goal_id=goal_id, active_goal_id=data.active_goal_id, status=goal.status if goal else None,
            created_ids=created_ids or {}, changed_todo_ids=changed_ids or [],
            journal_sequence=data.journal[-1].sequence if changed and data.journal else None,
            approval_mode=approval_mode,
        )

    def capture_guard(self, loop: IMainSessionLoop, round_id: str) -> GoalMutationGuard:
        sid = loop.loop.session_id
        self._state(sid, writable=True)
        if self._manager.get_loop(sid) is not loop or self._loops.get(sid) is not loop:
            self._reject("Goal operation belongs to a retired Loop", "goal_stale_operation")
        return GoalMutationGuard(session_id=sid, generation=self._generations.get(sid, 0),
                                 round_id=round_id, loop_instance_id=loop.loop.get_session_export_guard()[0])

    def _candidate(self, guard: GoalMutationGuard, revision: int, actor: str) -> SessionGoalsData:
        data = self._state(guard.session_id, writable=True)
        loop = self._loops.get(guard.session_id)
        if loop is None or self._manager.get_loop(guard.session_id) is not loop:
            self._reject("Goal operation belongs to a retired Loop", "goal_stale_operation")
        if (loop.loop.get_session_export_guard()[0] != guard.loop_instance_id
                or self._generations.get(guard.session_id, 0) != guard.generation):
            self._reject("Goal operation is no longer current", "goal_stale_operation")
        if loop.loop.is_interrupted():
            self._reject("Goal operation is no longer current", "goal_stale_operation")
        if not loop.loop.is_primary_agent(actor):
            self._reject("Only the main Agent can manage session goals", "goal_actor_forbidden")
        if loop.loop.current_agentspace_round(actor) != guard.round_id:
            self._reject("Goal operation belongs to a finished reply", "goal_stale_operation")
        if data.revision != revision:
            self._reject("Goal revision changed; read the current state", "goal_revision_conflict", data.revision)
        return data.model_copy(deep=True)

    @staticmethod
    def _create_todos(data: SessionGoalsData, items: list[TodoCreateInput]) -> dict[str, str]:
        created: dict[str, str] = {}
        for item in items:
            identity = uuid.uuid4().hex
            now = _now()
            data.todos.append(SessionTodoItem(id=identity, content=item.content, status=item.status,
                                             cancel_reason=item.cancel_reason, created_at=now, updated_at=now))
            created[item.client_key] = identity
        return created

    def update_todos(self, guard: GoalMutationGuard, request: TodoMutationRequest, actor: str) -> GoalMutationReceipt:
        validate_mutation_request(request)
        data = self._candidate(guard, request.expected_revision, actor)
        original_order = [item.id for item in data.todos]
        by_id = {item.id: item for item in data.todos}
        changed_ids = [item.id for item in request.update] + request.delete_ids
        if any(identity not in by_id for identity in changed_ids):
            self._reject("TODO does not exist", "goal_todo_not_found")
        active = self._record(data, data.active_goal_id) if data.active_goal_id else None
        if active and set(active.todo_ids) & set(request.delete_ids):
            self._reject("Detach the completed or cancelled TODO before deleting it", "goal_todo_associated")
        before = [_snapshot(by_id[identity]) for identity in changed_ids]
        for update in request.update:
            item = by_id[update.id]
            if update.content is not None:
                item.content = update.content
            if update.status is not None:
                item.status = update.status
            if item.status is TodoStatus.cancelled:
                if update.cancel_reason is not None:
                    item.cancel_reason = update.cancel_reason
                if not item.cancel_reason or not item.cancel_reason.strip():
                    self._reject("Cancelled TODOs require a reason")
            else:
                if update.cancel_reason is not None:
                    self._reject("Only cancelled TODOs can have a cancellation reason")
                item.cancel_reason = None
            item.updated_at = _now()
        deleted = set(request.delete_ids)
        data.todos = [item for item in data.todos if item.id not in deleted]
        created = self._create_todos(data, request.create)
        changed_ids.extend(created.values())
        if request.order is not None:
            by_id = {item.id: item for item in data.todos}
            if set(request.order) != set(by_id):
                self._reject("Order must cover all resulting TODO IDs exactly once")
            data.todos = [by_id[identity] for identity in request.order]
        after = [_snapshot(item) for item in data.todos if item.id in changed_ids]
        self._journal(data, GoalJournalKind.todos_changed, actor, request.note,
                      goal_id=data.active_goal_id, before=before, after=after,
                      before_order=original_order if request.order is not None else None,
                      after_order=[item.id for item in data.todos] if request.order is not None else None)
        self._save(data)
        return self._receipt(data, changed=True, goal_id=data.active_goal_id,
                             created_ids=created, changed_ids=changed_ids)

    def start_goal(self, guard: GoalMutationGuard, request: GoalStartRequest, actor: str) -> GoalMutationReceipt:
        validate_mutation_request(request)
        data = self._candidate(guard, request.expected_revision, actor)
        if data.active_goal_id is not None:
            self._reject("This session already has a running goal", "goal_already_running")
        if not set(request.todo_ids) <= {item.id for item in data.todos}:
            self._reject("An associated TODO does not exist", "goal_todo_not_found")
        mode = self._approval.mode_store.get_mode(data.session_id)
        if mode is not ApprovalMode.YOLO and self._approval.backend_manager.get_backend() is None:
            self._reject("A configured approval Profile is required", "goal_approval_unavailable")
        created = self._create_todos(data, request.new_todos)
        goal = SessionGoalRecord(id=uuid.uuid4().hex, title=request.title, objective=request.objective,
                                 todo_ids=[*request.todo_ids, *created.values()],
                                 created_sequence=data.next_sequence, started_at=_now())
        data.goals.append(goal)
        data.active_goal_id = goal.id
        self._journal(data, GoalJournalKind.started, actor, request.note, goal_id=goal.id,
                      after=self._linked(data, goal), after_title=goal.title, after_objective=goal.objective)
        validate_state(data)
        changed_mode = mode is ApprovalMode.MANUAL
        try:
            if changed_mode:
                self._approval.mode_store.set_mode_strict(data.session_id, ApprovalMode.HANDSFREE)
            self._save(data)
        except BaseException as primary:
            if changed_mode:
                try:
                    self._approval.mode_store.set_mode_strict(data.session_id, mode)
                except BaseException as rollback:
                    failure = SessionGoalsPersistenceFailure("Goal startup and approval rollback failed")
                    failure.__cause__ = BaseExceptionGroup("Goal startup rollback", [primary, rollback])
                    self._runtime.record_failure(failure)
                    raise failure
            raise
        self.request_idle_check(data.session_id)
        return self._receipt(data, changed=True, goal_id=goal.id, created_ids=created,
                             changed_ids=list(created.values()),
                             approval_mode=ApprovalMode.HANDSFREE if changed_mode else mode)

    def _running_goal(self, data: SessionGoalsData, goal_id: str) -> SessionGoalRecord:
        goal = self._record(data, goal_id)
        if data.active_goal_id != goal_id or goal.status is not GoalStatus.running:
            self._reject("Goal is not currently running", "goal_not_running")
        return goal

    def update_goal(self, guard: GoalMutationGuard, request: GoalUpdateRequest, actor: str) -> GoalMutationReceipt:
        validate_mutation_request(request)
        data = self._candidate(guard, request.expected_revision, actor)
        goal = self._running_goal(data, request.goal_id)
        todos = {item.id: item for item in data.todos}
        if not set(request.add_todo_ids) <= set(todos):
            self._reject("Associated TODO does not exist", "goal_todo_not_found")
        if set(request.add_todo_ids) & set(goal.todo_ids) or not set(request.remove_todo_ids) <= set(goal.todo_ids):
            self._reject("Goal association change does not match current associations")
        if any(todos[identity].status not in (TodoStatus.completed, TodoStatus.cancelled) for identity in request.remove_todo_ids):
            self._reject("Only completed or cancelled TODOs can be detached")
        old = self._linked(data, goal)
        old_title, old_objective = goal.title, goal.objective
        goal.todo_ids = [identity for identity in goal.todo_ids if identity not in request.remove_todo_ids] + request.add_todo_ids
        if not goal.todo_ids:
            self._reject("A running goal must retain at least one associated TODO")
        if request.title is not None:
            goal.title = request.title
        if request.objective is not None:
            goal.objective = request.objective
        self._journal(data, GoalJournalKind.goal_changed, actor, request.note, goal_id=goal.id,
                      before=old, after=self._linked(data, goal), before_title=old_title,
                      after_title=goal.title, before_objective=old_objective, after_objective=goal.objective)
        self._save(data)
        return self._receipt(data, changed=True, goal_id=goal.id)

    def append_log(self, guard: GoalMutationGuard, request: GoalLogRequest, actor: str) -> GoalMutationReceipt:
        validate_mutation_request(request)
        data = self._candidate(guard, request.expected_revision, actor)
        self._running_goal(data, request.goal_id)
        self._journal(data, GoalJournalKind.note, actor, request.note, goal_id=request.goal_id)
        self._save(data)
        return self._receipt(data, changed=True, goal_id=request.goal_id)

    def _finish(self, data: SessionGoalsData, goal: SessionGoalRecord, *, status: GoalStatus,
                reason: str, actor: str, report: str | None = None,
                kind: GoalJournalKind = GoalJournalKind.closed) -> GoalMutationReceipt:
        goal.final_todos = self._linked(data, goal)
        goal.status = status
        goal.ended_at = _now()
        goal.report = report
        goal.close_reason = reason
        data.active_goal_id = None
        self._journal(data, kind, actor, reason, goal_id=goal.id, after=goal.final_todos)
        self.invalidate(data.session_id)
        self._save(data)
        return self._receipt(data, changed=True, goal_id=goal.id)

    def close_goal(self, guard: GoalMutationGuard, request: GoalCloseRequest, actor: str) -> GoalMutationReceipt:
        validate_mutation_request(request)
        data = self._candidate(guard, request.expected_revision, actor)
        goal = self._running_goal(data, request.goal_id)
        if request.outcome == "succeeded" and any(
                item.status not in (TodoStatus.completed, TodoStatus.cancelled) for item in self._linked(data, goal)):
            self._reject("All associated TODOs must be completed or cancelled before success")
        return self._finish(data, goal, status=GoalStatus(request.outcome), actor=actor,
                            reason="Goal closed by the main Agent.", report=request.report)

    def end_goal(self, session_id: str, goal_id: str, *, status: GoalStatus, reason: str) -> GoalMutationReceipt:
        self._assert_owner()
        if status not in (GoalStatus.failed, GoalStatus.cancelled, GoalStatus.interrupted):
            raise ValueError("System goal closure requires a failure, cancellation or interruption")
        data = self._states.get(session_id)
        if data is None:
            if not self._manager.exists(session_id):
                self._reject("Session does not exist", "session_not_found")
            data = self._store.load(session_id)
            self._states[session_id] = data
        goal = self._record(data, goal_id)
        if goal.status is not GoalStatus.running or data.continuation_session_id is not None:
            return self._receipt(data, changed=False, goal_id=goal.id)
        if data.active_goal_id != goal_id:
            self._reject("Goal no longer owns this session", "goal_not_running")
        candidate = data.model_copy(deep=True)
        return self._finish(candidate, self._record(candidate, goal_id), status=status,
                            reason=reason, actor=SYSTEM_CHARACTER_NAME)

    def end_active(self, session_id: str, *, status: GoalStatus, reason: str) -> GoalMutationReceipt:
        self._assert_owner()
        data = self._states.get(session_id)
        if data is None:
            if not self._manager.exists(session_id):
                self._reject("Session does not exist", "session_not_found")
            data = self._store.load(session_id)
            self._states[session_id] = data
        if data.active_goal_id is None:
            return self._receipt(data, changed=False)
        return self.end_goal(session_id, data.active_goal_id, status=status, reason=reason)

    def cancel_goal(self, session_id: str, goal_id: str, *, reason: str) -> GoalMutationReceipt:
        data = self._state(session_id)
        goal = self._record(data, goal_id)
        if goal.status is not GoalStatus.running:
            return self._receipt(data, changed=False, goal_id=goal_id)
        self._state(session_id, writable=True)
        return self.end_goal(session_id, goal_id, status=GoalStatus.cancelled, reason=reason)

    @staticmethod
    def _goal_summary(data: SessionGoalsData, goal: SessionGoalRecord) -> GoalSummary:
        counts = _counts(SessionGoalService._linked(data, goal))
        return GoalSummary(id=goal.id, title=goal.title, status=goal.status,
                           created_sequence=goal.created_sequence, started_at=goal.started_at,
                           ended_at=goal.ended_at, todo_count=len(goal.todo_ids),
                           completed_count=counts.completed, cancelled_count=counts.cancelled)

    def _continuation_available(self, data: SessionGoalsData) -> bool | None:
        if data.continuation_session_id is None:
            return None
        return self._manager.exists(data.continuation_session_id)

    def summary(self, session_id: str) -> SessionGoalsSummary:
        data = self._state(session_id)
        info = self._manager.get(session_id)
        active = self._record(data, data.active_goal_id) if data.active_goal_id else None
        return SessionGoalsSummary(
            session_id=session_id, revision=data.revision, todo_counts=_counts(data.todos),
            goal_count=len(data.goals), active_goal=self._goal_summary(data, active) if active else None,
            latest_journal_sequence=data.journal[-1].sequence if data.journal else None,
            latest_journal_at=data.journal[-1].timestamp if data.journal else None,
            readonly=data.continuation_session_id is not None or bool(info and info.status is SessionStatus.archived),
            continuation_session_id=data.continuation_session_id,
            continuation_available=self._continuation_available(data),
            waiting_for_cron=bool(active) and self._cron.has_pending_agent_notification(session_id),
        )

    def read_todos(self, session_id: str, *, offset: int, limit: int,
                   expected_revision: int | None = None) -> SessionTodosPage:
        validate_page(offset, limit)
        data = self._state(session_id)
        if expected_revision is not None and expected_revision != data.revision:
            self._reject("TODO page changed", "goal_revision_conflict", data.revision)
        active = self._record(data, data.active_goal_id) if data.active_goal_id else None
        ids = set(active.todo_ids) if active else set()
        return SessionTodosPage(session_id=session_id, revision=data.revision, offset=offset, limit=limit,
                                total=len(data.todos), items=[SessionTodoView(todo=item.model_copy(deep=True),
                                in_active_goal=item.id in ids) for item in data.todos[offset:offset + limit]])

    def read_goals(self, session_id: str, *, before_sequence: int | None, limit: int) -> SessionGoalsPage:
        validate_page(0, limit)
        data = self._state(session_id)
        if before_sequence is not None:
            require_counter(before_sequence, "before_sequence", minimum=1)
        matches = [item for item in reversed(data.goals) if before_sequence is None or item.created_sequence < before_sequence]
        page = matches[:limit]
        return SessionGoalsPage(session_id=session_id, revision=data.revision,
                                items=[self._goal_summary(data, goal) for goal in page],
                                next_before_sequence=page[-1].created_sequence if len(matches) > limit else None)

    def read_goal(self, session_id: str, goal_id: str) -> GoalDetailResponse:
        data = self._state(session_id)
        goal = self._record(data, goal_id)
        info = self._manager.get(session_id)
        detail = GoalDetailInfo(id=goal.id, title=goal.title, objective=goal.objective,
                               status=goal.status, created_sequence=goal.created_sequence, started_at=goal.started_at,
                               ended_at=goal.ended_at, report=goal.report, close_reason=goal.close_reason,
                               todo_counts=_counts(self._linked(data, goal)))
        return GoalDetailResponse(session_id=session_id, revision=data.revision, goal=detail,
                                  journal_before_sequence=data.next_sequence,
                                  continuation_session_id=data.continuation_session_id,
                                  continuation_available=self._continuation_available(data),
                                  readonly=goal.status is not GoalStatus.running or data.continuation_session_id is not None
                                  or bool(info and info.status is SessionStatus.archived))

    def read_goal_todos(self, session_id: str, goal_id: str, *, offset: int, limit: int,
                       expected_revision: int | None = None) -> GoalTodosPage:
        validate_page(offset, limit)
        data = self._state(session_id)
        goal = self._record(data, goal_id)
        immutable = goal.status is not GoalStatus.running or data.continuation_session_id is not None
        if not immutable and expected_revision is not None and expected_revision != data.revision:
            self._reject("Goal TODO page changed", "goal_revision_conflict", data.revision)
        items = self._linked(data, goal)
        return GoalTodosPage(session_id=session_id, goal_id=goal_id, revision=data.revision,
                             offset=offset, limit=limit, total=len(items), items=items[offset:offset + limit], immutable=immutable)

    def read_journal(self, session_id: str, *, goal_id: str | None = None,
                     before_sequence: int | None = None, limit: int,
                     after_sequence: int | None = None, through_sequence: int | None = None) -> GoalJournalPage:
        validate_page(0, limit)
        data = self._state(session_id)
        if goal_id is not None:
            self._record(data, goal_id)
        if before_sequence is not None and after_sequence is not None:
            self._reject("before_sequence and after_sequence are mutually exclusive")
        if through_sequence is not None and after_sequence is None:
            self._reject("through_sequence requires after_sequence")
        for value in (before_sequence, after_sequence, through_sequence):
            if value is not None:
                require_counter(value, "journal cursor")
        if after_sequence is not None:
            through = through_sequence if through_sequence is not None else data.next_sequence - 1
            if through >= data.next_sequence or through < after_sequence:
                self._reject("Journal interval is outside the committed sequence range")
            matches = [entry for entry in data.journal if after_sequence < entry.sequence <= through
                       and (goal_id is None or entry.goal_id == goal_id)]
            page = matches[:limit]
            more = len(matches) > limit
            return GoalJournalPage(session_id=session_id, revision=data.revision, goal_id=goal_id,
                                   items=[entry.model_copy(deep=True) for entry in page], direction="after",
                                   through_sequence=through, has_more=more,
                                   next_after_sequence=page[-1].sequence if more else through)
        matches = [entry for entry in reversed(data.journal) if (before_sequence is None or entry.sequence < before_sequence)
                   and (goal_id is None or entry.goal_id == goal_id)]
        page = matches[:limit]
        return GoalJournalPage(session_id=session_id, revision=data.revision, goal_id=goal_id,
                               items=[entry.model_copy(deep=True) for entry in page], direction="before",
                               next_before_sequence=page[-1].sequence if len(matches) > limit else None,
                               has_more=len(matches) > limit)

    def prompt_snapshot(self, session_id: str, actor: str) -> GoalPromptSnapshot:
        data = self._state(session_id)
        loop = self._loops.get(session_id)
        can_manage = loop is not None and loop.loop.is_primary_agent(actor)
        goal = self._record(data, data.active_goal_id) if data.active_goal_id else None
        linked = self._linked(data, goal) if goal else []
        remaining = GOAL_PROMPT_MAX_CHARS
        truncated = False

        def excerpt(text: str) -> str:
            nonlocal remaining, truncated
            if len(text) <= remaining:
                remaining -= len(text)
                return text
            truncated = True
            count = max(0, remaining - len(GOAL_PROMPT_TRUNCATION_MARKER))
            result = text[:count] + GOAL_PROMPT_TRUNCATION_MARKER if remaining else ""
            remaining = 0
            return result

        title = excerpt(goal.title) if goal else None
        objective = excerpt(goal.objective) if goal else None
        visible: list[GoalTodoSnapshot] = []
        for item in linked[:GOAL_PROMPT_MAX_ITEMS]:
            if remaining <= len(GOAL_PROMPT_TRUNCATION_MARKER):
                break
            content = excerpt(item.content)
            # 展示副本不替换正典；取消原因在预算不足时整项省略，保持快照语义。
            reason = item.cancel_reason
            if reason is not None and len(reason) > remaining:
                truncated = True
                break
            if reason is not None:
                remaining -= len(reason)
            visible.append(GoalTodoSnapshot(todo_id=item.todo_id, content=content,
                                            status=item.status, cancel_reason=reason))
        return GoalPromptSnapshot(session_id=session_id, revision=data.revision, can_manage=can_manage,
                                  active_goal_id=data.active_goal_id, title_excerpt=title, objective_excerpt=objective,
                                  todo_counts=_counts(data.todos), goal_todo_counts=_counts(linked), linked_todos=visible,
                                  omitted_linked_todo_count=len(linked) - len(visible), text_truncated=truncated)

    def invalidate(self, session_id: str) -> None:
        self._assert_owner()
        self._generations[session_id] = self._generations.get(session_id, 0) + 1
        handle = self._checks.pop(session_id, None)
        if handle is not None:
            handle.cancel()

    def bind_loop(self, session_id: str, loop: IMainSessionLoop) -> None:
        self._assert_owner()
        self.invalidate(session_id)
        self._loops[session_id] = loop
        self.request_idle_check(session_id)

    def unbind_loop(self, session_id: str, *, expected_loop: IMainSessionLoop) -> None:
        """Release only the expected runtime binding without changing stored goals."""
        self._assert_owner()
        if self._loops.get(session_id) is not expected_loop:
            return
        self.invalidate(session_id)
        self._loops.pop(session_id)

    def is_running(self, session_id: str) -> bool:
        self._assert_owner()
        data = self._states.get(session_id)
        return bool(data and data.active_goal_id and not self._frozen
                    and session_id not in self._failed_state_writes
                    and session_id not in self._handoff_blocked and not self.is_terminating(session_id))

    def accepts_ticket(self, session_id: str, ticket: GoalExecutionTicket) -> bool:
        self._assert_owner()
        data = self._states.get(session_id)
        info = self._manager.get(session_id)
        return bool(self._runtime.state is ApplicationState.RUNNING and self.is_running(session_id)
                    and data and data.active_goal_id == ticket.goal_id
                    and self._generations.get(session_id, 0) == ticket.generation
                    and info and info.status is SessionStatus.active and not self._manager.is_session_deleting(session_id))

    async def publish_approval_mode(self, session_id: str) -> None:
        loop = self._loops.get(session_id) or self._manager.get_loop(session_id)
        if loop is None:
            raise LifecycleFailure("Approval mode publication requires an active session Loop")
        await loop.loop.publish_output(ApprovalModeOutput(
            session_id=session_id,
            mode=self._approval.mode_store.get_mode(session_id),
        ))

    def request_idle_check(self, session_id: str) -> None:
        self._event_loop.call_soon_threadsafe(self._schedule_idle_check, session_id)

    def _schedule_idle_check(self, session_id: str) -> None:
        if self._frozen or self._runtime.state is not ApplicationState.RUNNING or session_id in self._checks:
            return
        try:
            if not self.is_running(session_id):
                return
            self._checks[session_id] = self._event_loop.call_soon(self._check_idle, session_id)
        except BaseException as error:
            self._checks.pop(session_id, None)
            self._runtime.record_failure(error)

    def _check_idle(self, session_id: str) -> None:
        self._checks.pop(session_id, None)
        try:
            if not self.is_running(session_id) or self._runtime.state is not ApplicationState.RUNNING:
                return
            info = self._manager.get(session_id)
            loop = self._loops.get(session_id)
            if (info is None or info.status is not SessionStatus.active or self._manager.is_session_deleting(session_id)
                    or loop is None or self._manager.get_loop(session_id) is not loop
                    or loop.loop.session_id != session_id or loop.has_pending_replies() or loop.has_active_round()):
                return
            queue = loop.loop.message_queue
            if queue is None or not queue.is_idle_for_background_input():
                return
            data = self._states[session_id]
            if data.active_goal_id is None:
                return
            goal = self._record(data, data.active_goal_id)
            ticket = GoalExecutionTicket(goal_id=goal.id, generation=self._generations.get(session_id, 0))
            text = (read_template(GOAL_CONTINUE_TEMPLATE).replace("{{goal_id}}", goal.id)
                    .replace("{{title}}", goal.title).replace("{{revision}}", str(data.revision)))
            if not text.strip():
                raise LifecycleFailure("Goal continuation template is missing")
            # 拒绝准入时等待Cron或输入轮次的真实状态事件，禁止自调度忙检查。
            self._cron.try_when_no_agent_notification(
                session_id, lambda: queue.try_accept_goal_message(ticket, text, loop.primary_agent_name),
            )
        except ApplicationStoppingError:
            return
        except BaseException as error:
            self._runtime.record_failure(error)

    def is_terminating(self, session_id: str) -> bool:
        return bool(self._terminations.get(session_id))

    @contextmanager
    def termination_scope(self, session_id: str) -> Iterator[None]:
        self._assert_owner()
        token = uuid.uuid4().hex
        tokens = self._terminations.setdefault(session_id, set())
        first = not tokens
        tokens.add(token)
        try:
            if first:
                self.invalidate(session_id)
                self.end_active(session_id, status=GoalStatus.cancelled, reason=GOAL_TERMINATION_REASON)
            yield
        finally:
            tokens.discard(token)
            if not tokens:
                self._terminations.pop(session_id, None)

    def freeze(self) -> None:
        self._assert_owner()
        self._frozen = True
        for sid in tuple(set(self._states) | set(self._loops)):
            self.invalidate(sid)

    def close_for_shutdown(self) -> None:
        self.freeze()
        failures = list(self._failed_state_writes.values())
        for sid, data in tuple(self._states.items()):
            if not data.active_goal_id or sid in self._failed_state_writes:
                continue
            try:
                self.end_goal(sid, data.active_goal_id, status=GoalStatus.interrupted, reason=GOAL_SHUTDOWN_REASON)
            except BaseException as error:
                failures.append(error)
        if failures:
            raise BaseExceptionGroup("Goal shutdown persistence failed", failures)

    def forget_session(self, session_id: str) -> None:
        self._assert_owner()
        self.invalidate(session_id)
        self._states.pop(session_id, None)
        self._loops.pop(session_id, None)
        self._terminations.pop(session_id, None)
        self._handoff_blocked.discard(session_id)
        # 失败事实保留到整个应用退出，不能因删除缓存变成成功。

    def initialize(self, session_ids: Sequence[str], *, recovery_index: GoalRecoveryIndex) -> None:
        self._assert_owner()
        if self._initialized:
            raise LifecycleFailure("Goal service was initialized twice")
        self._states = {sid: self._store.load(sid) for sid in session_ids}
        self._transfers = {record.id: record for record in self._store.list_transfers()}
        primary = {info.id: info for info in recovery_index.sessions}
        prepared = [item for item in self._transfers.values() if item.state is GoalTransferState.prepared]
        if prepared and not recovery_index.primary_trusted:
            raise SessionGoalsStorageError("Prepared goal transfers require the original primary session index")
        for record in prepared:
            source = primary.get(record.source_session_id)
            target = self._states.get(record.target_session_id)
            if source is None:
                raise SessionGoalsStorageError("Prepared transfer source is missing from the primary index")
            resolved = record.model_copy(deep=True)
            if source.status is SessionStatus.archived:
                target_info = primary.get(record.target_session_id)
                if target_info is None or record.source_session_id not in target_info.parents:
                    raise SessionGoalsStorageError("Committed continuation target is missing from the primary index or has mismatched parents")
                if target is None or target.incoming_transfer_id != record.id:
                    raise SessionGoalsStorageError("Committed continuation target is missing or mismatched")
                origin = self._states.get(record.source_session_id)
                if origin is None or origin.outgoing_transfer_id != record.id:
                    raise SessionGoalsStorageError("Committed continuation source is mismatched")
                resolved.state = GoalTransferState.committed
                resolved.committed_at = _now()
                resolved.source_before = None
                self._save_transfer(resolved)
            elif source.status is SessionStatus.active:
                if record.source_before is None:
                    raise SessionGoalsStorageError("Prepared transfer has no rollback source")
                self._save(record.source_before.model_copy(deep=True))
                if target is not None and target.active_goal_id is not None:
                    self.end_goal(target.session_id, target.active_goal_id, status=GoalStatus.interrupted,
                                  reason=GOAL_TRANSFER_ABORT_REASON)
                resolved.state = GoalTransferState.aborted
                self._save_transfer(resolved)
            else:
                raise SessionGoalsStorageError("Cannot establish whether goal continuation committed")
        for record in self._transfers.values():
            if record.state is not GoalTransferState.committed:
                continue
            for sid, source_side in ((record.source_session_id, True), (record.target_session_id, False)):
                data = self._states.get(sid)
                if data is None:
                    # 新target可尚未有goal文件；合法删除才允许缺文件，不能空根猜回滚。
                    if not self._manager.exists(sid):
                        authorized = {item.session_id for item in record.deletion_authorizations}
                        if sid in authorized:
                            continue
                        raise SessionGoalsStorageError("Goal transfer endpoint is missing without deletion authorization")
                    data = self._store.load(sid)
                    self._states[sid] = data
                identity = data.outgoing_transfer_id if source_side else data.incoming_transfer_id
                if identity != record.id:
                    raise SessionGoalsStorageError("Goal transfer endpoint identity mismatch")
        for data in tuple(self._states.values()):
            for identity in (data.incoming_transfer_id, data.outgoing_transfer_id):
                if identity is not None and identity not in self._transfers:
                    raise SessionGoalsStorageError("Goal state references a missing transfer record")
            if data.active_goal_id is not None:
                candidate = data.model_copy(deep=True)
                self._finish(candidate, self._record(candidate, data.active_goal_id), status=GoalStatus.interrupted,
                             reason=GOAL_RECOVERY_REASON, actor=SYSTEM_CHARACTER_NAME, kind=GoalJournalKind.recovered)
        self._initialized = True

    def prepare_continuation(self, source_id: str, target_id: str) -> GoalContinuationTransfer:
        source = self._state(source_id, writable=True)
        target = self._state(target_id, writable=True)
        if source_id == target_id or target.revision or target.todos or target.goals or target.incoming_transfer_id:
            self._reject("Continuation target must be a newly created empty session")
        identity = uuid.uuid4().hex
        before = source.model_copy(deep=True)
        source_after = source.model_copy(deep=True)
        target_after = source.model_copy(deep=True)
        target_after.session_id = target_id
        target_after.incoming_transfer_id = identity
        target_after.outgoing_transfer_id = None
        target_after.continuation_session_id = None
        source_after.outgoing_transfer_id = identity
        source_after.continuation_session_id = target_id
        source_after.active_goal_id = None
        for data in (source_after, target_after):
            self._journal(data, GoalJournalKind.transferred, SYSTEM_CHARACTER_NAME,
                          f"Session goal state continued from {source_id} to {target_id}.", goal_id=source.active_goal_id)
            validate_state(data)
        loop = self._loops.get(source_id)
        if loop is None:
            raise LifecycleFailure("Continuation source has no bound Loop")
        handoff = GoalContinuationHandoff(source_id=source_id, target_id=target_id,
                                         goal_id=source.active_goal_id, transfer_id=identity,
                                         source_loop_instance_id=loop.loop.get_session_export_guard()[0])
        return GoalContinuationTransfer(source_id=source_id, target_id=target_id, transfer_id=identity,
                                        source_before=before, source_after=source_after, target_after=target_after,
                                        handoff=handoff)

    def commit_continuation(self, transfer: GoalContinuationTransfer) -> None:
        """Prepare durable endpoints; the caller owns the subsequent strict index commit."""
        self._assert_owner()
        self._handoff_blocked.update((transfer.source_id, transfer.target_id))
        self.invalidate(transfer.source_id)
        self.invalidate(transfer.target_id)
        self._save_transfer(GoalTransferRecord(id=transfer.transfer_id, source_session_id=transfer.source_id,
                            target_session_id=transfer.target_id, created_at=_now(),
                            source_before=transfer.source_before.model_copy(deep=True)))
        # 暂不发布：S4之前仍由调用级材料承担两根的回滚责任。
        self._store.save(transfer.target_after)
        self._store.save(transfer.source_after)

    def rollback_continuation(self, transfer: GoalContinuationTransfer) -> None:
        self._assert_owner()
        if transfer.index_committed:
            raise LifecycleFailure("A committed goal continuation cannot be rolled back")
        try:
            self._store.save(transfer.source_before)
            self._states[transfer.source_id] = transfer.source_before
            record = self._transfers.get(transfer.transfer_id)
            if record is not None:
                aborted = record.model_copy(deep=True)
                aborted.state = GoalTransferState.aborted
                self._save_transfer(aborted)
        except BaseException as error:
            self._failed_state_writes[transfer.source_id] = error
            self._handoff_blocked.update((transfer.source_id, transfer.target_id))
            self._runtime.record_failure(error)
            raise
        self._handoff_blocked.discard(transfer.source_id)
        self._handoff_blocked.discard(transfer.target_id)

    def publish_committed_continuation(self, transfer: GoalContinuationTransfer) -> None:
        # S4之后只发布已准备的数据，不读写磁盘、不触发回调。
        self._states[transfer.source_id] = transfer.source_after
        self._states[transfer.target_id] = transfer.target_after
        self._pending_handoffs[transfer.source_id] = transfer.handoff

    def finish_continuation_record(self, transfer: GoalContinuationTransfer) -> None:
        self._assert_owner()
        record = self._transfers[transfer.transfer_id].model_copy(deep=True)
        record.state = GoalTransferState.committed
        record.committed_at = _now()
        record.source_before = None
        self._save_transfer(record)

    def complete_continuation_handoff(self, source_id: str, target_id: str, loop: IMainSessionLoop) -> None:
        self._assert_owner()
        pending = self._pending_handoffs.get(source_id)
        if pending is None or pending.target_id != target_id or loop.loop.session_id != target_id:
            raise LifecycleFailure("Goal continuation handoff does not match its owner")
        if self._manager.get_loop(target_id) is not loop:
            raise LifecycleFailure("Goal continuation Loop has not been installed")
        self._loops.pop(source_id, None)
        self._pending_handoffs.pop(source_id)
        self._handoff_blocked.discard(target_id)
        self.bind_loop(target_id, loop)

    def fail_continuation_handoff(self, source_id: str, target_id: str, *, reason: str) -> None:
        self._assert_owner()
        pending = self._pending_handoffs.get(source_id)
        if pending is None or pending.target_id != target_id:
            raise LifecycleFailure("Failed goal continuation has no committed handoff owner")
        if pending.goal_id is not None:
            self.end_goal(target_id, pending.goal_id, status=GoalStatus.failed, reason=reason)

    def end_for_loop_failure(self, session_id: str, loop_instance_id: str, *, reason: str) -> None:
        self._assert_owner()
        pending = self._pending_handoffs.get(session_id)
        if pending is not None:
            if pending.source_loop_instance_id == loop_instance_id:
                self.fail_continuation_handoff(session_id, pending.target_id, reason=reason)
            return
        loop = self._loops.get(session_id)
        if loop is None or loop.loop.get_session_export_guard()[0] != loop_instance_id:
            return
        self.end_active(session_id, status=GoalStatus.failed, reason=reason)

    def authorize_session_deletion(self, session_id: str) -> None:
        self._assert_owner()
        if not self._manager.is_session_deleting(session_id):
            raise LifecycleFailure("Goal deletion authorization requires admitted session deletion")
        self.invalidate(session_id)
        for record in tuple(self._transfers.values()):
            if record.state is not GoalTransferState.committed or session_id not in (record.source_session_id, record.target_session_id):
                continue
            if any(item.session_id == session_id for item in record.deletion_authorizations):
                continue
            candidate = record.model_copy(deep=True)
            candidate.deletion_authorizations.append(GoalTransferDeletionAuthorization(session_id=session_id, authorized_at=_now()))
            self._save_transfer(candidate)
