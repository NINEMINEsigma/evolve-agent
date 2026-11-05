import type { GoalJournalEntry, GoalJournalKind, GoalStatus, SessionTodoItem, TodoStatus } from "@origin/features/sessionGoals/types";
import type { PreviewGoalRecord } from "../types";
import labels from "./goalsLabels.json";

export function previewGoalId(sequence: number): string {
  return `000000000000000000000000${sequence.toString(16).padStart(8, "0")}`;
}
export function previewTodo(id: string, content: string, status: TodoStatus = "pending"): SessionTodoItem {
  const timestamp = "2026-11-04T10:00:00+00:00";
  return { id, content, status, cancel_reason: status === "cancelled" ? labels.cancelReason : null, created_at: timestamp, updated_at: timestamp };
}
export function previewGoal(id: string, title: string, objective: string, todos: SessionTodoItem[], status: GoalStatus = "running"): PreviewGoalRecord {
  return { id, title, objective, status, todo_ids: todos.map((item) => item.id), created_sequence: 1,
    started_at: "2026-11-04T10:00:00+00:00", ended_at: status === "running" ? null : "2026-11-04T10:30:00+00:00",
    report: status === "running" ? null : labels.defaultReport, close_reason: status === "running" ? null : labels.closedReason,
    final_todos: status === "running" ? [] : todos.map((item) => ({ todo_id: item.id, content: item.content, status: item.status, cancel_reason: item.cancel_reason })) };
}
export function previewJournalEntry(sequence: number, goalId: string | null, kind: GoalJournalKind, note: string): GoalJournalEntry {
  return { sequence, goal_id: goalId, kind, timestamp: new Date(Date.UTC(2026, 10, 4, 10, 0, sequence)).toISOString(), actor: "main-agent", note,
    before_todos: [], after_todos: [], before_title: null, after_title: null, before_objective: null, after_objective: null, before_order: [], after_order: [] };
}
