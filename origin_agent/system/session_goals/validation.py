"""Explicit validation of goal storage and invocation candidates."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import re
from typing import TypeVar

from entity.constant.session_goals import (
    GOAL_CONTENT_MAX_CHARS, GOAL_MUTATION_MAX_ITEMS, GOAL_NOTE_MAX_CHARS,
    GOAL_PAGE_MAX_LIMIT, GOAL_REPORT_MAX_CHARS, GOAL_TITLE_MAX_CHARS,
    SESSION_GOAL_ID_PATTERN, SESSION_GOAL_TRANSFERS_DIR_NAME,
)
from entity.error import SessionGoalsRequestError, SessionGoalsStorageError
from entity.puretype.session_goals import (
    GoalCloseRequest, GoalJournalEntry, GoalJournalKind, GoalLogRequest,
    GoalStartRequest, GoalStatus, GoalTodoSnapshot, GoalTransferDeletionAuthorization,
    GoalTransferRecord, GoalTransferState, GoalUpdateRequest, SessionGoalRecord,
    SessionGoalsData, SessionTodoItem, TodoMutationRequest, TodoStatus,
)

T = TypeVar("T")


def require_text(value: object, label: str, maximum: int | None = None) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    if maximum is not None and len(value) > maximum:
        raise ValueError(f"{label} exceeds {maximum} characters")
    return value


def validate_session_id(session_id: object) -> str:
    value = require_text(session_id, "session_id")
    if (value in {".", ".."} or value.casefold() == SESSION_GOAL_TRANSFERS_DIR_NAME.casefold()
            or value != value.strip() or value.endswith(".")
            or any(char in value for char in '/\\<>:"|?*')
            or any(ord(char) < 32 for char in value)
            or Path(value).name != value):
        raise ValueError("Invalid session ID")
    return value


def require_goal_id(value: object, label: str = "goal_id") -> str:
    text = require_text(value, label)
    if re.fullmatch(SESSION_GOAL_ID_PATTERN, text) is None:
        raise ValueError(f"{label} must be a lowercase UUID hex string")
    return text


def require_counter(value: object, label: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer >= {minimum}")
    return value


def require_timestamp(value: object, label: str) -> datetime:
    text = require_text(value, label)
    result = datetime.fromisoformat(text)
    if result.tzinfo is None or result.utcoffset() != timedelta(0):
        raise ValueError(f"{label} must include the UTC offset")
    return result


def require_items(value: object, item_type: type[T], label: str) -> list[T]:
    if not isinstance(value, list) or any(type(item) is not item_type for item in value):
        raise TypeError(f"{label} must be a list of {item_type.__name__}")
    return value


def require_unique_ids(value: object, label: str) -> list[str]:
    items = require_items(value, str, label)
    for item in items:
        require_goal_id(item, label)
    if len(items) != len(set(items)):
        raise ValueError(f"{label} contains duplicate IDs")
    return items


def _optional_text(value: object, label: str, maximum: int) -> None:
    if value is not None:
        require_text(value, label, maximum)


def _todo_fields(content: object, status: object, cancel_reason: object) -> None:
    require_text(content, "TODO content", GOAL_CONTENT_MAX_CHARS)
    if type(status) is not TodoStatus:
        raise TypeError("TODO status must be TodoStatus")
    if status is TodoStatus.cancelled:
        require_text(cancel_reason, "TODO cancellation reason", GOAL_NOTE_MAX_CHARS)
    elif cancel_reason is not None:
        raise ValueError("Only a cancelled TODO may have a cancellation reason")


def validate_todo(item: SessionTodoItem) -> None:
    if type(item) is not SessionTodoItem:
        raise TypeError("Expected SessionTodoItem")
    require_goal_id(item.id, "TODO ID")
    _todo_fields(item.content, item.status, item.cancel_reason)
    created = require_timestamp(item.created_at, "TODO created_at")
    updated = require_timestamp(item.updated_at, "TODO updated_at")
    if updated < created:
        raise ValueError("TODO updated_at precedes created_at")


def validate_snapshot(item: GoalTodoSnapshot) -> None:
    if type(item) is not GoalTodoSnapshot:
        raise TypeError("Expected GoalTodoSnapshot")
    require_goal_id(item.todo_id, "snapshot TODO ID")
    _todo_fields(item.content, item.status, item.cancel_reason)


def _snapshots(value: object, label: str) -> list[GoalTodoSnapshot]:
    snapshots = require_items(value, GoalTodoSnapshot, label)
    for snapshot in snapshots:
        validate_snapshot(snapshot)
    if len({item.todo_id for item in snapshots}) != len(snapshots):
        raise ValueError(f"{label} contains duplicate snapshots")
    return snapshots


def _validate_goal(record: SessionGoalRecord, todos: dict[str, SessionTodoItem]) -> None:
    require_goal_id(record.id)
    require_text(record.title, "goal title", GOAL_TITLE_MAX_CHARS)
    require_text(record.objective, "goal objective", GOAL_CONTENT_MAX_CHARS)
    if type(record.status) is not GoalStatus:
        raise TypeError("Goal status must be GoalStatus")
    ids = require_unique_ids(record.todo_ids, "goal TODO IDs")
    if not ids:
        raise ValueError("A goal must retain at least one associated TODO")
    require_counter(record.created_sequence, "goal created_sequence", minimum=1)
    started = require_timestamp(record.started_at, "goal started_at")
    snapshots = _snapshots(record.final_todos, "final TODO snapshots")
    if record.status is GoalStatus.running:
        if record.ended_at is not None or record.report is not None or record.close_reason is not None or snapshots:
            raise ValueError("Running goals cannot contain terminal fields")
        if any(item_id not in todos for item_id in ids):
            raise ValueError("Running goal references a missing TODO")
    else:
        ended = require_timestamp(record.ended_at, "goal ended_at")
        if ended < started:
            raise ValueError("Goal ended_at precedes started_at")
        require_text(record.close_reason, "goal close_reason", GOAL_NOTE_MAX_CHARS)
        _optional_text(record.report, "goal report", GOAL_REPORT_MAX_CHARS)
        if [item.todo_id for item in snapshots] != ids:
            raise ValueError("Terminal goal snapshots must match its associated TODO order")
        if record.status is GoalStatus.succeeded:
            require_text(record.report, "successful goal report", GOAL_REPORT_MAX_CHARS)
            if any(item.status not in (TodoStatus.completed, TodoStatus.cancelled) for item in snapshots):
                raise ValueError("A successful goal has unfinished TODOs")


def _validate_entry(entry: GoalJournalEntry, goals: dict[str, SessionGoalRecord]) -> None:
    require_counter(entry.sequence, "journal sequence", minimum=1)
    if entry.goal_id is not None:
        require_goal_id(entry.goal_id)
        if entry.goal_id not in goals:
            raise ValueError("Journal references an unknown goal")
    if type(entry.kind) is not GoalJournalKind:
        raise TypeError("Journal kind must be GoalJournalKind")
    require_timestamp(entry.timestamp, "journal timestamp")
    require_text(entry.actor, "journal actor")
    require_text(entry.note, "journal note", GOAL_NOTE_MAX_CHARS)
    _snapshots(entry.before_todos, "journal before_todos")
    _snapshots(entry.after_todos, "journal after_todos")
    _optional_text(entry.before_title, "before_title", GOAL_TITLE_MAX_CHARS)
    _optional_text(entry.after_title, "after_title", GOAL_TITLE_MAX_CHARS)
    _optional_text(entry.before_objective, "before_objective", GOAL_CONTENT_MAX_CHARS)
    _optional_text(entry.after_objective, "after_objective", GOAL_CONTENT_MAX_CHARS)
    require_unique_ids(entry.before_order, "before_order")
    require_unique_ids(entry.after_order, "after_order")
    if entry.kind in (GoalJournalKind.started, GoalJournalKind.goal_changed,
                      GoalJournalKind.note, GoalJournalKind.closed, GoalJournalKind.recovered):
        if entry.goal_id is None:
            raise ValueError("This journal event requires a goal ID")


def validate_state(data: SessionGoalsData) -> None:
    """Validate actual model instances, not a lossy dictionary projection."""
    if type(data) is not SessionGoalsData:
        raise TypeError("Goal storage root must be SessionGoalsData")
    validate_session_id(data.session_id)
    require_counter(data.revision, "revision")
    require_counter(data.next_sequence, "next_sequence", minimum=1)
    todo_items = require_items(data.todos, SessionTodoItem, "todos")
    for item in todo_items:
        validate_todo(item)
    todos = {item.id: item for item in todo_items}
    if len(todos) != len(todo_items):
        raise ValueError("Duplicate TODO IDs")
    goal_items = require_items(data.goals, SessionGoalRecord, "goals")
    for record in goal_items:
        _validate_goal(record, todos)
    goals = {record.id: record for record in goal_items}
    if len(goals) != len(goal_items):
        raise ValueError("Duplicate goal IDs")
    running = [record.id for record in goal_items if record.status is GoalStatus.running]
    if len(running) > 1:
        raise ValueError("More than one running goal in a session")
    if data.active_goal_id is not None:
        require_goal_id(data.active_goal_id)
        if data.active_goal_id is not None and data.active_goal_id not in goals:
            raise ValueError("Active goal must reference an existing goal")
    if data.continuation_session_id is None:
        if data.outgoing_transfer_id is not None or running != ([data.active_goal_id] if data.active_goal_id else []):
            raise ValueError("Active goal identity is inconsistent")
    else:
        validate_session_id(data.continuation_session_id)
        if data.continuation_session_id == data.session_id or data.active_goal_id is not None:
            raise ValueError("Continuation source must be read-only and refer to another session")
        require_goal_id(data.outgoing_transfer_id, "outgoing_transfer_id")
    if data.incoming_transfer_id is not None:
        require_goal_id(data.incoming_transfer_id, "incoming_transfer_id")
        if data.incoming_transfer_id == data.outgoing_transfer_id:
            raise ValueError("Incoming and outgoing transfer identities must differ")
    journal = require_items(data.journal, GoalJournalEntry, "journal")
    starts: dict[str, int] = {}
    closes: set[str] = set()
    open_goal: str | None = None
    for expected_sequence, entry in enumerate(journal, start=1):
        _validate_entry(entry, goals)
        if entry.sequence != expected_sequence:
            raise ValueError("Journal sequences must be contiguous and append-only")
        if entry.kind is GoalJournalKind.started:
            if entry.goal_id in starts or open_goal is not None:
                raise ValueError("Duplicate or overlapping goal start event")
            if entry.goal_id is not None:
                starts[entry.goal_id] = entry.sequence
                open_goal = entry.goal_id
        elif entry.goal_id is not None and entry.goal_id != open_goal:
            raise ValueError("Goal event must belong to the currently open goal")
        if entry.kind in (GoalJournalKind.closed, GoalJournalKind.recovered):
            if entry.goal_id in closes:
                raise ValueError("Duplicate goal terminal event")
            if entry.goal_id is not None:
                closes.add(entry.goal_id)
                open_goal = None
    if data.next_sequence != len(journal) + 1 or data.revision != len(journal):
        raise ValueError("Goal revision and next sequence must match committed journal events")
    for record in goal_items:
        if starts.get(record.id) != record.created_sequence:
            raise ValueError("Goal creation does not match its journal event")
        if (record.id in closes) != (record.status is not GoalStatus.running):
            raise ValueError("Goal terminal status does not match its journal")


def validate_transfer(record: GoalTransferRecord) -> None:
    if type(record) is not GoalTransferRecord:
        raise TypeError("Transfer root must be GoalTransferRecord")
    require_goal_id(record.id, "transfer ID")
    validate_session_id(record.source_session_id)
    validate_session_id(record.target_session_id)
    if record.source_session_id == record.target_session_id:
        raise ValueError("A continuation requires distinct sessions")
    if type(record.state) is not GoalTransferState:
        raise TypeError("Transfer state must be GoalTransferState")
    created = require_timestamp(record.created_at, "transfer created_at")
    if record.state is GoalTransferState.committed:
        committed = require_timestamp(record.committed_at, "transfer committed_at")
        if committed < created or record.source_before is not None:
            raise ValueError("Invalid committed transfer fields")
    else:
        if record.committed_at is not None:
            raise ValueError("Uncommitted transfer has a committed timestamp")
        if record.state is GoalTransferState.prepared and record.source_before is None:
            raise ValueError("Prepared transfer requires its source snapshot")
    if record.source_before is not None:
        validate_state(record.source_before)
        if record.source_before.session_id != record.source_session_id:
            raise ValueError("Transfer source snapshot belongs to another session")
        if record.source_before.continuation_session_id is not None:
            raise ValueError("Transfer source snapshot is already transferred")
    authorizations = require_items(record.deletion_authorizations, GoalTransferDeletionAuthorization, "deletion authorizations")
    seen: set[str] = set()
    for authorization in authorizations:
        validate_session_id(authorization.session_id)
        if authorization.session_id not in (record.source_session_id, record.target_session_id) or authorization.session_id in seen:
            raise ValueError("Invalid or duplicate transfer deletion authorization")
        require_timestamp(authorization.authorized_at, "deletion authorized_at")
        seen.add(authorization.session_id)
    if authorizations and record.state is not GoalTransferState.committed:
        raise ValueError("Only committed transfers may contain deletion authorizations")


def validate_loaded_state(data: object, session_id: str) -> SessionGoalsData:
    try:
        if not isinstance(data, SessionGoalsData):
            raise TypeError("Unexpected goal storage root")
        validate_state(data)
        if data.session_id != session_id:
            raise ValueError("Goal storage session identity mismatch")
    except (ValueError, TypeError, AttributeError) as error:
        raise SessionGoalsStorageError(f"Invalid goal data for session {session_id}") from error
    return data


def validate_loaded_transfer(data: object, transfer_id: str) -> GoalTransferRecord:
    try:
        if not isinstance(data, GoalTransferRecord):
            raise TypeError("Unexpected transfer storage root")
        validate_transfer(data)
        if data.id != transfer_id:
            raise ValueError("Transfer file identity mismatch")
    except (ValueError, TypeError, AttributeError) as error:
        raise SessionGoalsStorageError(f"Invalid goal transfer {transfer_id}") from error
    return data


def validate_page(offset: int, limit: int) -> None:
    try:
        require_counter(offset, "offset")
        require_counter(limit, "limit", minimum=1)
        if limit > GOAL_PAGE_MAX_LIMIT:
            raise ValueError("Page limit is too large")
    except ValueError as error:
        raise SessionGoalsRequestError(str(error), code="goal_invalid_request") from error


def validate_mutation_request(
    request: TodoMutationRequest | GoalStartRequest | GoalUpdateRequest | GoalLogRequest | GoalCloseRequest,
) -> None:
    """Check cross-field request facts before creating any state candidates."""
    try:
        require_counter(request.expected_revision, "expected_revision")
        if isinstance(request, GoalCloseRequest):
            require_goal_id(request.goal_id)
            require_text(request.report, "report", GOAL_REPORT_MAX_CHARS)
            if request.outcome not in ("succeeded", "failed"):
                raise ValueError("Unsupported goal close outcome")
            return
        require_text(request.note, "note", GOAL_NOTE_MAX_CHARS)
        if isinstance(request, TodoMutationRequest):
            if len(request.create) + len(request.update) + len(request.delete_ids) > GOAL_MUTATION_MAX_ITEMS:
                raise ValueError("Too many TODO operations in one request")
            keys = [require_text(item.client_key, "client_key", GOAL_TITLE_MAX_CHARS) for item in request.create]
            if len(keys) != len(set(keys)):
                raise ValueError("Duplicate client keys")
            for item in request.create:
                _todo_fields(item.content, item.status, item.cancel_reason)
            updates = [item.id for item in request.update]
            require_unique_ids(updates, "update IDs")
            require_unique_ids(request.delete_ids, "delete IDs")
            if set(updates) & set(request.delete_ids):
                raise ValueError("A TODO cannot be updated and deleted together")
            if request.order is not None:
                require_unique_ids(request.order, "order")
            for item in request.update:
                _optional_text(item.content, "TODO content", GOAL_CONTENT_MAX_CHARS)
                _optional_text(item.cancel_reason, "cancel_reason", GOAL_NOTE_MAX_CHARS)
                if item.status is not None and type(item.status) is not TodoStatus:
                    raise TypeError("Invalid TODO update status")
        elif isinstance(request, GoalStartRequest):
            require_text(request.title, "title", GOAL_TITLE_MAX_CHARS)
            require_text(request.objective, "objective", GOAL_CONTENT_MAX_CHARS)
            require_unique_ids(request.todo_ids, "goal TODO IDs")
            if not request.todo_ids and not request.new_todos:
                raise ValueError("Starting a goal requires at least one TODO")
            if len(request.todo_ids) + len(request.new_todos) > GOAL_MUTATION_MAX_ITEMS:
                raise ValueError("Too many TODO associations in one request")
            keys = [require_text(item.client_key, "client_key", GOAL_TITLE_MAX_CHARS) for item in request.new_todos]
            if len(keys) != len(set(keys)):
                raise ValueError("Duplicate client keys")
            for item in request.new_todos:
                _todo_fields(item.content, item.status, item.cancel_reason)
        elif isinstance(request, GoalUpdateRequest):
            require_goal_id(request.goal_id)
            _optional_text(request.title, "title", GOAL_TITLE_MAX_CHARS)
            _optional_text(request.objective, "objective", GOAL_CONTENT_MAX_CHARS)
            require_unique_ids(request.add_todo_ids, "added IDs")
            require_unique_ids(request.remove_todo_ids, "removed IDs")
            if len(request.add_todo_ids) + len(request.remove_todo_ids) > GOAL_MUTATION_MAX_ITEMS:
                raise ValueError("Too many goal association operations")
            if set(request.add_todo_ids) & set(request.remove_todo_ids):
                raise ValueError("Cannot add and remove the same association")
        elif isinstance(request, GoalLogRequest):
            require_goal_id(request.goal_id)
        else:
            raise TypeError("Unknown goal mutation request")
    except (ValueError, TypeError) as error:
        raise SessionGoalsRequestError(str(error), code="goal_invalid_request") from error
