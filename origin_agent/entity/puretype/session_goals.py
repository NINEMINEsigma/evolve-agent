"""Pre-message data contracts for session TODOs, goals and continuation records."""

from __future__ import annotations

from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr

from entity.constant.session_goals import (
    GOAL_CONTENT_MAX_CHARS, GOAL_MUTATION_MAX_ITEMS, GOAL_NOTE_MAX_CHARS,
    GOAL_REPORT_MAX_CHARS, GOAL_TITLE_MAX_CHARS, SESSION_GOAL_ID_PATTERN,
    GOAL_PAGE_MAX_LIMIT, GOAL_PAGE_DEFAULT_LIMIT,
)
from .approval import ApprovalMode
from .session import MainSessionInterruptResult, SessionInfo


GoalId = Annotated[str, Field(strict=True, pattern=f"^{SESSION_GOAL_ID_PATTERN}$")]
GoalCounter = Annotated[int, Field(strict=True, ge=0)]
GoalSequence = Annotated[int, Field(strict=True, ge=1)]
GoalTitle = Annotated[str, Field(strict=True, min_length=1, max_length=GOAL_TITLE_MAX_CHARS)]
GoalContent = Annotated[str, Field(strict=True, min_length=1, max_length=GOAL_CONTENT_MAX_CHARS)]
GoalNote = Annotated[str, Field(strict=True, min_length=1, max_length=GOAL_NOTE_MAX_CHARS)]
GoalReportText = Annotated[str, Field(strict=True, min_length=1, max_length=GOAL_REPORT_MAX_CHARS)]


class TodoStatus(str, Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"
    cancelled = "cancelled"


class GoalStatus(str, Enum):
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    interrupted = "interrupted"


class GoalJournalKind(str, Enum):
    todos_changed = "todos_changed"
    started = "started"
    goal_changed = "goal_changed"
    note = "note"
    closed = "closed"
    transferred = "transferred"
    recovered = "recovered"


class GoalTransferState(str, Enum):
    prepared = "prepared"
    committed = "committed"
    aborted = "aborted"


class GoalDataModel(BaseModel):
    # easysave重建仍须业务显式验证；此配置保护正常构造与HTTP输入。
    model_config = ConfigDict(extra="forbid")


class SessionTodoItem(GoalDataModel):
    id: GoalId
    content: GoalContent
    status: TodoStatus = TodoStatus.pending
    cancel_reason: GoalNote | None = None
    created_at: StrictStr
    updated_at: StrictStr


class GoalTodoSnapshot(GoalDataModel):
    todo_id: GoalId
    content: GoalContent
    status: TodoStatus
    cancel_reason: GoalNote | None = None


class SessionGoalRecord(GoalDataModel):
    id: GoalId
    title: GoalTitle
    objective: GoalContent
    status: GoalStatus = GoalStatus.running
    todo_ids: list[GoalId] = Field(default_factory=list)
    created_sequence: GoalSequence
    started_at: StrictStr
    ended_at: StrictStr | None = None
    report: GoalReportText | None = None
    close_reason: GoalNote | None = None
    final_todos: list[GoalTodoSnapshot] = Field(default_factory=list)


class GoalJournalEntry(GoalDataModel):
    sequence: GoalSequence
    goal_id: GoalId | None = None
    kind: GoalJournalKind
    timestamp: StrictStr
    actor: StrictStr
    note: GoalNote
    before_todos: list[GoalTodoSnapshot] = Field(default_factory=list)
    after_todos: list[GoalTodoSnapshot] = Field(default_factory=list)
    before_title: GoalTitle | None = None
    after_title: GoalTitle | None = None
    before_objective: GoalContent | None = None
    after_objective: GoalContent | None = None
    before_order: list[GoalId] = Field(default_factory=list)
    after_order: list[GoalId] = Field(default_factory=list)


class SessionGoalsData(GoalDataModel):
    session_id: StrictStr
    revision: GoalCounter = 0
    next_sequence: GoalSequence = 1
    todos: list[SessionTodoItem] = Field(default_factory=list)
    goals: list[SessionGoalRecord] = Field(default_factory=list)
    journal: list[GoalJournalEntry] = Field(default_factory=list)
    active_goal_id: GoalId | None = None
    continuation_session_id: StrictStr | None = None
    incoming_transfer_id: GoalId | None = None
    outgoing_transfer_id: GoalId | None = None


class GoalTransferDeletionAuthorization(GoalDataModel):
    session_id: StrictStr
    authorized_at: StrictStr


class GoalTransferRecord(GoalDataModel):
    id: GoalId
    source_session_id: StrictStr
    target_session_id: StrictStr
    state: GoalTransferState = GoalTransferState.prepared
    created_at: StrictStr
    committed_at: StrictStr | None = None
    source_before: SessionGoalsData | None = None
    deletion_authorizations: list[GoalTransferDeletionAuthorization] = Field(default_factory=list)


class TodoCreateInput(GoalDataModel):
    client_key: GoalTitle
    content: GoalContent
    status: TodoStatus = TodoStatus.pending
    cancel_reason: GoalNote | None = None


class TodoUpdateInput(GoalDataModel):
    id: GoalId
    content: GoalContent | None = None
    status: TodoStatus | None = None
    cancel_reason: GoalNote | None = None


class TodoMutationRequest(GoalDataModel):
    expected_revision: GoalCounter
    create: list[TodoCreateInput] = Field(default_factory=list, max_length=GOAL_MUTATION_MAX_ITEMS)
    update: list[TodoUpdateInput] = Field(default_factory=list, max_length=GOAL_MUTATION_MAX_ITEMS)
    delete_ids: list[GoalId] = Field(default_factory=list, max_length=GOAL_MUTATION_MAX_ITEMS)
    order: list[GoalId] | None = None
    note: GoalNote


class GoalStartRequest(GoalDataModel):
    expected_revision: GoalCounter
    title: GoalTitle
    objective: GoalContent
    todo_ids: list[GoalId] = Field(default_factory=list, max_length=GOAL_MUTATION_MAX_ITEMS)
    new_todos: list[TodoCreateInput] = Field(default_factory=list, max_length=GOAL_MUTATION_MAX_ITEMS)
    note: GoalNote


class GoalUpdateRequest(GoalDataModel):
    expected_revision: GoalCounter
    goal_id: GoalId
    title: GoalTitle | None = None
    objective: GoalContent | None = None
    add_todo_ids: list[GoalId] = Field(default_factory=list, max_length=GOAL_MUTATION_MAX_ITEMS)
    remove_todo_ids: list[GoalId] = Field(default_factory=list, max_length=GOAL_MUTATION_MAX_ITEMS)
    note: GoalNote


class GoalLogRequest(GoalDataModel):
    expected_revision: GoalCounter
    goal_id: GoalId
    note: GoalNote


class GoalCloseRequest(GoalDataModel):
    expected_revision: GoalCounter
    goal_id: GoalId
    outcome: Literal["succeeded", "failed"]
    report: GoalReportText


class ReadTodosRequest(GoalDataModel):
    offset: GoalCounter = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=GOAL_PAGE_MAX_LIMIT)] = GOAL_PAGE_DEFAULT_LIMIT


class ReadGoalRequest(GoalDataModel):
    goal_id: GoalId | None = None
    section: Literal["detail", "history", "journal", "todos"] = "detail"
    offset: GoalCounter = 0
    limit: Annotated[int, Field(strict=True, ge=1, le=GOAL_PAGE_MAX_LIMIT)] = GOAL_PAGE_DEFAULT_LIMIT
    before_sequence: GoalSequence | None = None
    after_sequence: GoalCounter | None = None
    through_sequence: GoalCounter | None = None


class GoalMutationReceipt(GoalDataModel):
    session_id: StrictStr
    revision: GoalCounter
    changed: StrictBool
    goal_id: GoalId | None = None
    active_goal_id: GoalId | None = None
    status: GoalStatus | None = None
    created_ids: dict[str, str] = Field(default_factory=dict)
    changed_todo_ids: list[GoalId] = Field(default_factory=list)
    journal_sequence: GoalSequence | None = None
    approval_mode: ApprovalMode | None = None


class TodoStatusCounts(GoalDataModel):
    pending: GoalCounter = 0
    in_progress: GoalCounter = 0
    completed: GoalCounter = 0
    cancelled: GoalCounter = 0


class GoalSummary(GoalDataModel):
    id: GoalId
    title: GoalTitle
    status: GoalStatus
    created_sequence: GoalSequence
    started_at: StrictStr
    ended_at: StrictStr | None = None
    todo_count: GoalCounter
    completed_count: GoalCounter
    cancelled_count: GoalCounter


class SessionGoalsSummary(GoalDataModel):
    session_id: StrictStr
    revision: GoalCounter
    todo_counts: TodoStatusCounts
    goal_count: GoalCounter
    active_goal: GoalSummary | None = None
    latest_journal_sequence: GoalSequence | None = None
    latest_journal_at: StrictStr | None = None
    readonly: StrictBool
    continuation_session_id: StrictStr | None = None
    continuation_available: StrictBool | None = None
    waiting_for_cron: StrictBool = False


class SessionTodoView(GoalDataModel):
    todo: SessionTodoItem
    in_active_goal: StrictBool


class SessionTodosPage(GoalDataModel):
    session_id: StrictStr
    revision: GoalCounter
    offset: GoalCounter
    limit: GoalSequence
    total: GoalCounter
    items: list[SessionTodoView] = Field(default_factory=list)


class SessionGoalsPage(GoalDataModel):
    session_id: StrictStr
    revision: GoalCounter
    items: list[GoalSummary] = Field(default_factory=list)
    next_before_sequence: GoalSequence | None = None


class GoalDetailInfo(GoalDataModel):
    id: GoalId
    title: GoalTitle
    objective: GoalContent
    status: GoalStatus
    created_sequence: GoalSequence
    started_at: StrictStr
    ended_at: StrictStr | None = None
    report: GoalReportText | None = None
    close_reason: GoalNote | None = None
    todo_counts: TodoStatusCounts


class GoalDetailResponse(GoalDataModel):
    session_id: StrictStr
    revision: GoalCounter
    goal: GoalDetailInfo
    journal_before_sequence: GoalSequence | None = None
    continuation_session_id: StrictStr | None = None
    continuation_available: StrictBool | None = None
    readonly: StrictBool


class GoalTodosPage(GoalDataModel):
    session_id: StrictStr
    goal_id: GoalId
    revision: GoalCounter
    offset: GoalCounter
    limit: GoalSequence
    total: GoalCounter
    items: list[GoalTodoSnapshot] = Field(default_factory=list)
    immutable: StrictBool


class GoalJournalPage(GoalDataModel):
    session_id: StrictStr
    revision: GoalCounter
    goal_id: GoalId | None = None
    items: list[GoalJournalEntry] = Field(default_factory=list)
    direction: Literal["before", "after"]
    through_sequence: GoalCounter | None = None
    next_before_sequence: GoalSequence | None = None
    next_after_sequence: GoalCounter | None = None
    has_more: StrictBool


class GoalCancelRequest(GoalDataModel):
    reason: GoalNote | None = None


class GoalCancelResponse(GoalDataModel):
    session_id: StrictStr
    goal_id: GoalId
    revision: GoalCounter
    changed: StrictBool
    status: GoalStatus
    interrupt: MainSessionInterruptResult | None = None


class GoalMutationGuard(GoalDataModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_id: StrictStr
    generation: GoalCounter
    round_id: StrictStr
    loop_instance_id: StrictStr


class GoalPromptSnapshot(GoalDataModel):
    session_id: StrictStr
    revision: GoalCounter
    can_manage: StrictBool
    active_goal_id: GoalId | None = None
    title_excerpt: StrictStr | None = None
    objective_excerpt: StrictStr | None = None
    todo_counts: TodoStatusCounts
    goal_todo_counts: TodoStatusCounts
    linked_todos: list[GoalTodoSnapshot] = Field(default_factory=list)
    omitted_linked_todo_count: GoalCounter = 0
    text_truncated: StrictBool = False


class GoalContinuationHandoff(GoalDataModel):
    source_id: StrictStr
    target_id: StrictStr
    goal_id: GoalId | None = None
    source_loop_instance_id: StrictStr
    transfer_id: GoalId


class GoalContinuationTransfer(GoalDataModel):
    source_id: StrictStr
    target_id: StrictStr
    transfer_id: GoalId
    source_before: SessionGoalsData
    source_after: SessionGoalsData
    target_after: SessionGoalsData
    handoff: GoalContinuationHandoff
    index_committed: StrictBool = False


class GoalRecoveryIndex(GoalDataModel):
    primary_trusted: StrictBool
    sessions: list[SessionInfo] = Field(default_factory=list)
