import { fetchJsonWithTimeout } from "../../services/fetchJsonWithTimeout";
import { SESSION_GOALS } from "../../constants/sessionGoals";
import type {
  GoalCancelResponse, GoalDetailResponse, GoalJournalEntry, GoalJournalKind, GoalJournalPage,
  GoalStatus, GoalSummary, GoalTodosPage, MainSessionInterruptResult, SessionGoalsPage,
  SessionGoalsSummary, SessionTodosPage, TodoStatus,
} from "./types";

function record(value: unknown): Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid goal response object");
  return value as Record<string, unknown>;
}
function text(value: unknown, label: string): string {
  if (typeof value !== "string") throw new Error(`Invalid goal text: ${label}`);
  return value;
}
function integer(value: unknown, label: string): number {
  if (!Number.isSafeInteger(value) || (value as number) < 0) throw new Error(`Invalid goal counter: ${label}`);
  return value as number;
}
function positive(value: unknown, label: string): number {
  const result = integer(value, label);
  if (result === 0) throw new Error(`Invalid positive goal counter: ${label}`);
  return result;
}
function bool(value: unknown, label: string): boolean {
  if (typeof value !== "boolean") throw new Error(`Invalid goal boolean: ${label}`);
  return value;
}
function nullable<T>(value: unknown, decode: (value: unknown) => T): T | null {
  if (value === undefined) throw new Error("Missing nullable goal response field");
  return value === null ? null : decode(value);
}
function sid(value: unknown, expected: string): string {
  const actual = text(value, "session_id");
  if (actual !== expected) throw new Error("Goal response belongs to another session");
  return actual;
}
function decodeGoalId(value: unknown): string {
  const id = text(value, "goal_id");
  if (!/^[0-9a-f]{32}$/.test(id)) throw new Error("Invalid goal identity");
  return id;
}
function target(value: unknown, expected: string): string {
  const id = decodeGoalId(value);
  if (id !== expected) throw new Error("Goal response belongs to another goal");
  return id;
}
function status(value: unknown): GoalStatus {
  if (value === "running" || value === "succeeded" || value === "failed" || value === "cancelled" || value === "interrupted") return value;
  throw new Error("Invalid goal status");
}
function todoStatus(value: unknown): TodoStatus {
  if (value === "pending" || value === "in_progress" || value === "completed" || value === "cancelled") return value;
  throw new Error("Invalid TODO status");
}
function journalKind(value: unknown): GoalJournalKind {
  if (value === "todos_changed" || value === "started" || value === "goal_changed" || value === "note"
    || value === "closed" || value === "transferred" || value === "recovered") return value;
  throw new Error("Invalid goal journal kind");
}
function interruptStatus(value: unknown): MainSessionInterruptResult["status"] {
  if (value === "idle" || value === "cancelled" || value === "timeout" || value === "failed" || value === "not_found") return value;
  throw new Error("Invalid goal interrupt status");
}
function counts(value: unknown): import("./types").TodoStatusCounts {
  const data = record(value);
  return { pending: integer(data.pending, "pending"), in_progress: integer(data.in_progress, "in_progress"),
    completed: integer(data.completed, "completed"), cancelled: integer(data.cancelled, "cancelled") };
}
function todo(value: unknown): import("./types").SessionTodoItem {
  const data = record(value);
  return { id: decodeGoalId(data.id), content: text(data.content, "content"), status: todoStatus(data.status),
    cancel_reason: nullable(data.cancel_reason, (item) => text(item, "cancel_reason")),
    created_at: text(data.created_at, "created_at"), updated_at: text(data.updated_at, "updated_at") };
}
function snapshot(value: unknown): import("./types").GoalTodoSnapshot {
  const data = record(value);
  return { todo_id: decodeGoalId(data.todo_id), content: text(data.content, "content"), status: todoStatus(data.status),
    cancel_reason: nullable(data.cancel_reason, (item) => text(item, "cancel_reason")) };
}
function goalFields(data: Record<string, unknown>): Omit<GoalSummary, "todo_count" | "completed_count" | "cancelled_count"> {
  return { id: decodeGoalId(data.id), title: text(data.title, "title"), status: status(data.status),
    created_sequence: positive(data.created_sequence, "created_sequence"),
    started_at: text(data.started_at, "started_at"), ended_at: nullable(data.ended_at, (item) => text(item, "ended_at")) };
}
function summary(value: unknown): GoalSummary {
  const data = record(value);
  const result = { ...goalFields(data), todo_count: integer(data.todo_count, "todo_count"),
    completed_count: integer(data.completed_count, "completed_count"), cancelled_count: integer(data.cancelled_count, "cancelled_count") };
  if (result.completed_count + result.cancelled_count > result.todo_count) throw new Error("Invalid goal TODO counts");
  return result;
}
function list<T>(value: unknown, decode: (item: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new Error("Invalid goal list");
  return value.map(decode);
}
function unique<T>(items: T[], identity: (item: T) => string | number): T[] {
  if (new Set(items.map(identity)).size !== items.length) throw new Error("Duplicate goal response identities");
  return items;
}
function pageFields(data: Record<string, unknown>, offset: number, length: number): { offset: number; limit: number; total: number } {
  const actual = integer(data.offset, "offset"), limit = positive(data.limit, "limit"), total = integer(data.total, "total");
  if (actual !== offset || limit !== SESSION_GOALS.PAGE_LIMIT || length > limit || actual + length > total
    || (length === 0 && actual < total)) throw new Error("Invalid goal page range");
  return { offset: actual, limit, total };
}
async function get<T>(path: string, signal: AbortSignal, decode: (value: unknown) => T): Promise<T> {
  if (/^\/api\/sessions\/(?:\/|$)/.test(path)) throw new Error("Cannot query goals without a confirmed session ID");
  return fetchJsonWithTimeout(path, { signal }, { timeoutMs: SESSION_GOALS.READ_TIMEOUT_MS, phase: "session-goals" }, decode);
}
export function decodeSummary(value: unknown, sessionId: string): SessionGoalsSummary {
  const data = record(value);
  return { session_id: sid(data.session_id, sessionId), revision: integer(data.revision, "revision"),
    todo_counts: counts(data.todo_counts), goal_count: integer(data.goal_count, "goal_count"), active_goal: nullable(data.active_goal, summary),
    latest_journal_sequence: nullable(data.latest_journal_sequence, (item) => positive(item, "latest_journal_sequence")),
    latest_journal_at: nullable(data.latest_journal_at, (item) => text(item, "latest_journal_at")), readonly: bool(data.readonly, "readonly"),
    continuation_session_id: nullable(data.continuation_session_id, (item) => text(item, "continuation_session_id")),
    continuation_available: nullable(data.continuation_available, (item) => bool(item, "continuation_available")),
    waiting_for_cron: bool(data.waiting_for_cron, "waiting_for_cron") };
}
export function fetchGoalSummary(sessionId: string, signal: AbortSignal): Promise<SessionGoalsSummary> {
  return get(`/api/sessions/${encodeURIComponent(sessionId)}/goals/summary`, signal, (value) => decodeSummary(value, sessionId));
}
export function fetchTodos(sessionId: string, offset: number, expectedRevision: number | null, signal: AbortSignal): Promise<SessionTodosPage> {
  const params = new URLSearchParams({ offset: String(offset), limit: String(SESSION_GOALS.PAGE_LIMIT) });
  if (expectedRevision !== null) params.set("expected_revision", String(expectedRevision));
  return get(`/api/sessions/${encodeURIComponent(sessionId)}/todos?${params}`, signal, (value) => {
    const data = record(value);
    const items = unique(list(data.items, (item) => { const view = record(item);
      return { todo: todo(view.todo), in_active_goal: bool(view.in_active_goal, "in_active_goal") }; }), (item) => item.todo.id);
    const revision = integer(data.revision, "revision");
    if (expectedRevision !== null && revision !== expectedRevision) throw new Error("Unexpected TODO page revision");
    return { session_id: sid(data.session_id, sessionId), revision, ...pageFields(data, offset, items.length), items };
  });
}
export function fetchGoalHistory(sessionId: string, before: number | null, signal: AbortSignal): Promise<SessionGoalsPage> {
  const params = new URLSearchParams({ limit: String(SESSION_GOALS.PAGE_LIMIT) });
  if (before !== null) params.set("before_sequence", String(before));
  return get(`/api/sessions/${encodeURIComponent(sessionId)}/goals?${params}`, signal, (value) => {
    const data = record(value), items = unique(list(data.items, summary), (item) => item.id);
    const next = nullable(data.next_before_sequence, (item) => positive(item, "next_before_sequence"));
    if (items.length > SESSION_GOALS.PAGE_LIMIT || items.some((item, index) => (before !== null && item.created_sequence >= before)
      || (index > 0 && item.created_sequence >= items[index - 1].created_sequence))
      || (next !== null && (!items.length || next !== items[items.length - 1].created_sequence || (before !== null && next >= before)))) {
      throw new Error("Invalid goal history cursor");
    }
    return { session_id: sid(data.session_id, sessionId), revision: integer(data.revision, "revision"), items, next_before_sequence: next };
  });
}
export function fetchGoalDetail(sessionId: string, targetId: string, signal: AbortSignal): Promise<GoalDetailResponse> {
  return get(`/api/sessions/${encodeURIComponent(sessionId)}/goals/${encodeURIComponent(targetId)}`, signal, (value) => {
    const data = record(value), detail = record(data.goal);
    target(detail.id, targetId);
    return { session_id: sid(data.session_id, sessionId), revision: integer(data.revision, "revision"),
      goal: { ...goalFields(detail), objective: text(detail.objective, "objective"),
        report: nullable(detail.report, (item) => text(item, "report")), close_reason: nullable(detail.close_reason, (item) => text(item, "close_reason")),
        todo_counts: counts(detail.todo_counts) },
      journal_before_sequence: nullable(data.journal_before_sequence, (item) => positive(item, "journal_before_sequence")),
      continuation_session_id: nullable(data.continuation_session_id, (item) => text(item, "continuation_session_id")),
      continuation_available: nullable(data.continuation_available, (item) => bool(item, "continuation_available")), readonly: bool(data.readonly, "readonly") };
  });
}
export function fetchGoalTodos(sessionId: string, targetId: string, offset: number,
  expectedRevision: number | null, signal: AbortSignal): Promise<GoalTodosPage> {
  const params = new URLSearchParams({ offset: String(offset), limit: String(SESSION_GOALS.PAGE_LIMIT) });
  if (expectedRevision !== null) params.set("expected_revision", String(expectedRevision));
  return get(`/api/sessions/${encodeURIComponent(sessionId)}/goals/${encodeURIComponent(targetId)}/todos?${params}`, signal, (value) => {
    const data = record(value), items = unique(list(data.items, snapshot), (item) => item.todo_id);
    const revision = integer(data.revision, "revision"), immutable = bool(data.immutable, "immutable");
    if (!immutable && expectedRevision !== null && revision !== expectedRevision) throw new Error("Unexpected goal TODO page revision");
    return { session_id: sid(data.session_id, sessionId), goal_id: target(data.goal_id, targetId), revision,
      ...pageFields(data, offset, items.length), items, immutable };
  });
}
function journalEntry(value: unknown): GoalJournalEntry {
  const entry = record(value);
  return { sequence: positive(entry.sequence, "sequence"), goal_id: nullable(entry.goal_id, decodeGoalId), kind: journalKind(entry.kind),
    timestamp: text(entry.timestamp, "timestamp"), actor: text(entry.actor, "actor"), note: text(entry.note, "note"),
    before_todos: list(entry.before_todos, snapshot), after_todos: list(entry.after_todos, snapshot),
    before_title: nullable(entry.before_title, (value) => text(value, "before_title")), after_title: nullable(entry.after_title, (value) => text(value, "after_title")),
    before_objective: nullable(entry.before_objective, (value) => text(value, "before_objective")), after_objective: nullable(entry.after_objective, (value) => text(value, "after_objective")),
    before_order: list(entry.before_order, decodeGoalId), after_order: list(entry.after_order, decodeGoalId) };
}
export function fetchJournal(sessionId: string, targetId: string | null, direction: "before" | "after",
  sequence: number | null, through: number | null, signal: AbortSignal): Promise<GoalJournalPage> {
  const params = new URLSearchParams({ limit: String(SESSION_GOALS.PAGE_LIMIT) });
  if (targetId !== null) params.set("goal_id", targetId);
  if (sequence !== null) params.set(`${direction}_sequence`, String(sequence));
  if (through !== null) params.set("through_sequence", String(through));
  return get(`/api/sessions/${encodeURIComponent(sessionId)}/goal-journal?${params}`, signal, (value) => {
    const data = record(value), actualGoal = nullable(data.goal_id, decodeGoalId);
    if (actualGoal !== targetId || data.direction !== direction) throw new Error("Unexpected goal journal scope");
    const items = unique(list(data.items, journalEntry), (item) => item.sequence);
    const hasMore = bool(data.has_more, "has_more");
    const actualThrough = nullable(data.through_sequence, (item) => integer(item, "through_sequence"));
    const before = nullable(data.next_before_sequence, (item) => positive(item, "next_before_sequence"));
    const after = nullable(data.next_after_sequence, (item) => integer(item, "next_after_sequence"));
    if (items.length > SESSION_GOALS.PAGE_LIMIT || items.some((item, index) => (targetId !== null && item.goal_id !== targetId)
      || (index > 0 && (direction === "before" ? item.sequence >= items[index - 1].sequence : item.sequence <= items[index - 1].sequence)))) {
      throw new Error("Invalid goal journal items");
    }
    if (direction === "before") {
      if (actualThrough !== null || after !== null || hasMore !== (before !== null)
        || items.some((item) => sequence !== null && item.sequence >= sequence)
        || (before !== null && (!items.length || before !== items[items.length - 1].sequence))) throw new Error("Invalid backward journal cursor");
    } else {
      if (sequence === null || actualThrough === null || (through !== null && actualThrough !== through) || actualThrough < sequence
        || before !== null || after === null || items.some((item) => item.sequence <= sequence || item.sequence > actualThrough)
        || (hasMore ? !items.length || after !== items[items.length - 1].sequence || after <= sequence || after >= actualThrough
          : after !== actualThrough)) throw new Error("Invalid forward journal cursor");
    }
    return { session_id: sid(data.session_id, sessionId), revision: integer(data.revision, "revision"), goal_id: actualGoal,
      items, direction, through_sequence: actualThrough, next_before_sequence: before, next_after_sequence: after, has_more: hasMore };
  });
}
export function cancelGoal(sessionId: string, targetId: string, signal: AbortSignal): Promise<GoalCancelResponse> {
  if (!sessionId) throw new Error("Cannot cancel a goal without a confirmed session ID");
  return fetchJsonWithTimeout(`/api/sessions/${encodeURIComponent(sessionId)}/goals/${encodeURIComponent(targetId)}/cancel`,
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({}), signal },
    { timeoutMs: SESSION_GOALS.CANCEL_TIMEOUT_MS, phase: "goal-cancel" }, (value) => {
      const data = record(value);
      const interrupt = nullable(data.interrupt, (value) => {
        const result = record(value);
        return { accepted: bool(result.accepted, "accepted"), status: interruptStatus(result.status),
          session_id: sid(result.session_id, sessionId), reason: text(result.reason, "reason"),
          error: result.error === undefined ? null : nullable(result.error, (item) => text(item, "error")) };
      });
      return { session_id: sid(data.session_id, sessionId), goal_id: target(data.goal_id, targetId), revision: integer(data.revision, "revision"),
        changed: bool(data.changed, "changed"), status: status(data.status), interrupt };
    });
}
