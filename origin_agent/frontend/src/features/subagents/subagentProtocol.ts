import type { SubagentMessage, SubagentSession, SubagentSnapshotResponse, SubagentUpdate } from "../../types";

function object(value: unknown): Record<string, unknown> {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error("Invalid child session object");
  }
  return value as Record<string, unknown>;
}

function counter(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function nullableText(value: unknown): boolean {
  return value === null || typeof value === "string";
}

function decodeFeedback(raw: unknown): SubagentMessage[] {
  if (!Array.isArray(raw)) throw new Error("Invalid child feedback list");
  const userIndexes = new Set<number>();
  return raw.map((value) => {
    const item = object(value);
    if (typeof item.role !== "string" || (typeof item.content !== "string" && !Array.isArray(item.content))
      || (item.role === "tool_result" && typeof item.is_error !== "boolean")) {
      throw new Error("Invalid child feedback");
    }
    if (item.role === "user") {
      const index = item.history_index;
      if (!counter(index) || typeof item.context_ready !== "boolean" || userIndexes.has(index)
        || !nullableText(item.message_suffix) || !nullableText(item.dynamic_message_suffix)) {
        throw new Error("Invalid child user projection");
      }
      userIndexes.add(index);
    } else if ([item.history_index, item.context_ready, item.message_suffix, item.dynamic_message_suffix]
      .some((field) => field !== null && field !== undefined)) {
      throw new Error("Invalid child feedback projection fields");
    }
    return item as unknown as SubagentMessage;
  });
}

function decodeSession(value: unknown, removed: boolean): SubagentSession {
  const entry = object(value);
  const { session_id, name, status, interactive, pending_approvals } = entry;
  if (typeof session_id !== "string" || !session_id || typeof name !== "string"
    || (status !== "running" && status !== "completed" && status !== "terminated")
    || (interactive !== undefined && typeof interactive !== "boolean")
    || !Array.isArray(pending_approvals)) {
    throw new Error("Invalid child session metadata");
  }
  for (const entry of pending_approvals) {
    const approval = object(entry);
    if (typeof approval.tool_call_id !== "string" || typeof approval.tool_name !== "string") {
      throw new Error("Invalid child pending approval");
    }
    object(approval.arguments);
  }
  let reply_wait: SubagentSession["reply_wait"] = null;
  if (removed) {
    if (entry.reply_wait !== null || status === "running") throw new Error("Invalid child removal");
  } else {
    const wait = object(entry.reply_wait);
    if (typeof wait.waiting !== "boolean" || !counter(wait.revision) || (status !== "running" && wait.waiting)) {
      throw new Error("Invalid child reply wait");
    }
    reply_wait = { waiting: wait.waiting, revision: wait.revision };
  }
  return { session_id, name, status, interactive, reply_wait, pending_approvals, feedback: decodeFeedback(entry.feedback) };
}

export function decodeSessionSubagents(payload: unknown, sessionId: string): SubagentSnapshotResponse {
  const value = object(payload);
  if (value.session_id !== sessionId || !counter(value.publication_sequence)) {
    throw new Error("Invalid child snapshot scope or sequence");
  }
  const subagents = Object.fromEntries(Object.entries(object(value.subagents)).map(([id, value]) => {
    const session = decodeSession(value, false);
    if (session.session_id !== id) throw new Error("Invalid child snapshot identity");
    return [id, session];
  }));
  return { session_id: sessionId, publication_sequence: value.publication_sequence, subagents };
}

export function decodeSubagentUpdate(payload: unknown): SubagentUpdate {
  const value = object(payload);
  if (!counter(value.publication_sequence) || value.publication_sequence === 0 || typeof value._removed !== "boolean") {
    throw new Error("Invalid child update sequence or removal flag");
  }
  return { ...decodeSession(value, value._removed), publication_sequence: value.publication_sequence, _removed: value._removed };
}
