import type { SubagentSession } from "../../types";

export interface InputTargetScope { sessionId: string; epoch: number }
export type InputTargetSyncStatus = "loading" | "ready" | "error";
export interface AgentRosterSnapshot {
  scope: InputTargetScope;
  status: InputTargetSyncStatus;
  names: string[];
  error: string | null;
}
export interface SubagentTargetSnapshot {
  scope: InputTargetScope;
  status: InputTargetSyncStatus;
  sessions: Record<string, SubagentSession>;
  confirmedRunningIds: ReadonlySet<string>;
  confirmedUnavailableIds: ReadonlySet<string>;
  error: string | null;
}
export interface SubagentSnapshotToken extends InputTargetScope {
  requestSequence: number;
  wsRevision: number;
}
