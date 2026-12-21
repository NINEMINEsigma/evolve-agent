import type { SubagentSession } from "../../types";
import type { InputTargetScope, SubagentTargetSnapshot } from "./types";

export function sameTargetScope(left: InputTargetScope, right: InputTargetScope): boolean {
  return left.sessionId === right.sessionId && left.epoch === right.epoch;
}

export function isInteractiveSubagent(session: SubagentSession): boolean {
  return session.status === "running" && session.interactive !== false;
}

export function subagentInputBlock(
  scope: InputTargetScope, snapshot: SubagentTargetSnapshot, subagentId: string,
): "syncing" | "error" | "unavailable" | null {
  if (!sameTargetScope(scope, snapshot.scope)) return "syncing";
  const session = snapshot.sessions[subagentId];
  if (snapshot.confirmedUnavailableIds.has(subagentId)
    || (session && !isInteractiveSubagent(session))
    || (!session && snapshot.status === "ready")) return "unavailable";
  if (session && snapshot.confirmedRunningIds.has(subagentId)) return null;
  return snapshot.status === "error" ? "error" : "syncing";
}
