export type GoalReadChannel = "todos" | "history" | "detail" | "goalTodos" | "journal";
export type GoalJournalMode = "session" | "goal";

export interface GoalReadStatus {
  loading: boolean;
  error: string | null;
  stale: boolean;
}

export interface GoalRequestOwner {
  sessionId: string;
  generation: number;
  epoch: number;
  targetId: string | null;
}

export interface UseSessionGoalsState {
  sessionId: string;
  summary: SessionGoalsSummary | null;
  todos: SessionTodosPage | null;
  history: SessionGoalsPage | null;
  selectedGoal: GoalDetailResponse | null;
  selectedGoalTodos: GoalTodosPage | null;
  journal: GoalJournalEntry[];
  journalBefore: number | null;
  journalHasMore: boolean;
  journalHasUnread: boolean;
  journalMode: GoalJournalMode;
  readStatus: Record<GoalReadChannel, GoalReadStatus>;
  loading: boolean;
  error: string | null;
  cancelling: boolean;
  canCancel: boolean;
  cancelNotice: string | null;
  selectedGoalId: string | null;
  selectGoal: (goalId: string) => void;
  setJournalMode: (mode: GoalJournalMode) => void;
  loadMoreTodos: () => Promise<void>;
  loadMoreGoals: () => Promise<void>;
  loadMoreGoalTodos: () => Promise<void>;
  loadOlderJournal: () => Promise<void>;
  loadNewJournal: () => Promise<void>;
  refresh: () => Promise<void>;
  cancelActiveGoal: (goalId: string) => Promise<void>;
}

export type TodoStatus = "pending" | "in_progress" | "completed" | "cancelled";
export type GoalStatus = "running" | "succeeded" | "failed" | "cancelled" | "interrupted";
export type GoalJournalKind = "todos_changed" | "started" | "goal_changed" | "note" | "closed" | "transferred" | "recovered";

export interface SessionTodoItem {
  id: string;
  content: string;
  status: TodoStatus;
  cancel_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface GoalTodoSnapshot {
  todo_id: string;
  content: string;
  status: TodoStatus;
  cancel_reason: string | null;
}

export interface GoalSummary {
  id: string;
  title: string;
  status: GoalStatus;
  created_sequence: number;
  started_at: string;
  ended_at: string | null;
  todo_count: number;
  completed_count: number;
  cancelled_count: number;
}

export interface TodoStatusCounts {
  pending: number;
  in_progress: number;
  completed: number;
  cancelled: number;
}

export interface SessionGoalsSummary {
  session_id: string;
  revision: number;
  todo_counts: TodoStatusCounts;
  goal_count: number;
  active_goal: GoalSummary | null;
  latest_journal_sequence: number | null;
  latest_journal_at: string | null;
  readonly: boolean;
  continuation_session_id: string | null;
  continuation_available: boolean | null;
  waiting_for_cron: boolean;
}

export interface SessionTodoView {
  todo: SessionTodoItem;
  in_active_goal: boolean;
}

export interface SessionTodosPage {
  session_id: string;
  revision: number;
  offset: number;
  limit: number;
  total: number;
  items: SessionTodoView[];
}

export interface SessionGoalsPage {
  session_id: string;
  revision: number;
  items: GoalSummary[];
  next_before_sequence: number | null;
}

export interface GoalDetailInfo extends Omit<GoalSummary, "todo_count" | "completed_count" | "cancelled_count"> {
  objective: string;
  report: string | null;
  close_reason: string | null;
  todo_counts: TodoStatusCounts;
}

export interface GoalDetailResponse {
  session_id: string;
  revision: number;
  goal: GoalDetailInfo;
  journal_before_sequence: number | null;
  continuation_session_id: string | null;
  continuation_available: boolean | null;
  readonly: boolean;
}

export interface GoalTodosPage {
  session_id: string;
  goal_id: string;
  revision: number;
  offset: number;
  limit: number;
  total: number;
  items: GoalTodoSnapshot[];
  immutable: boolean;
}

export interface GoalJournalEntry {
  sequence: number;
  goal_id: string | null;
  kind: GoalJournalKind;
  timestamp: string;
  actor: string;
  note: string;
  before_todos: GoalTodoSnapshot[];
  after_todos: GoalTodoSnapshot[];
  before_title: string | null;
  after_title: string | null;
  before_objective: string | null;
  after_objective: string | null;
  before_order: string[];
  after_order: string[];
}

export interface GoalJournalPage {
  session_id: string;
  revision: number;
  goal_id: string | null;
  items: GoalJournalEntry[];
  direction: "before" | "after";
  through_sequence: number | null;
  next_before_sequence: number | null;
  next_after_sequence: number | null;
  has_more: boolean;
}

export interface MainSessionInterruptResult {
  accepted: boolean;
  status: "idle" | "cancelled" | "timeout" | "failed" | "not_found";
  session_id: string;
  reason: string;
  error?: string | null;
}

export interface GoalCancelResponse {
  session_id: string;
  goal_id: string;
  revision: number;
  changed: boolean;
  status: GoalStatus;
  interrupt: MainSessionInterruptResult | null;
}
