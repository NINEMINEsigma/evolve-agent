import type {
  GoalJournalEntry, GoalTodosPage, SessionGoalsPage, SessionTodosPage,
} from "./types";

interface OffsetPage<T> {
  offset: number;
  limit: number;
  total: number;
  items: T[];
}

function appendPrefix<T>(current: OffsetPage<T>, incoming: OffsetPage<T>, identity: (item: T) => string): T[] {
  if (current.offset !== 0 || incoming.offset !== current.items.length || current.total !== incoming.total
    || incoming.items.length > incoming.limit || incoming.offset + incoming.items.length > incoming.total
    || (incoming.items.length === 0 && incoming.offset < incoming.total)) {
    throw new Error("Invalid contiguous TODO page");
  }
  const ids = new Set(current.items.map(identity));
  for (const item of incoming.items) {
    const id = identity(item);
    if (ids.has(id)) throw new Error("Overlapping TODO page identities");
    ids.add(id);
  }
  return [...current.items, ...incoming.items];
}

export function mergeTodoPage(current: SessionTodosPage, incoming: SessionTodosPage): SessionTodosPage {
  if (current.session_id !== incoming.session_id || current.revision !== incoming.revision) {
    throw new Error("TODO pages belong to different session revisions");
  }
  return { ...incoming, offset: 0, items: appendPrefix(current, incoming, (item) => item.todo.id) };
}

export function mergeGoalTodoPage(current: GoalTodosPage, incoming: GoalTodosPage): GoalTodosPage {
  if (current.session_id !== incoming.session_id || current.goal_id !== incoming.goal_id
    || current.immutable !== incoming.immutable
    || (!current.immutable && current.revision !== incoming.revision)) {
    throw new Error("Goal TODO pages belong to different snapshots");
  }
  return { ...incoming, offset: 0, items: appendPrefix(current, incoming, (item) => item.todo_id) };
}

export function mergeGoalHistory(current: SessionGoalsPage, incoming: SessionGoalsPage,
  mode: "refresh" | "append"): SessionGoalsPage {
  if (current.session_id !== incoming.session_id) throw new Error("Goal histories belong to different sessions");
  const items = new Map(current.items.map((item) => [item.id, item]));
  incoming.items.forEach((item) => items.set(item.id, item));
  return {
    ...incoming,
    revision: mode === "refresh" ? incoming.revision : current.revision,
    items: [...items.values()].sort((left, right) => right.created_sequence - left.created_sequence),
  };
}

export function mergeGoalJournal(current: readonly GoalJournalEntry[], incoming: readonly GoalJournalEntry[]): GoalJournalEntry[] {
  const entries = new Map(current.map((item) => [item.sequence, item]));
  incoming.forEach((item) => entries.set(item.sequence, item));
  return [...entries.values()].sort((left, right) => right.sequence - left.sequence);
}
