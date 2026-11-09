import type { MainAgentIdentityDto, OperationNotice, SubagentSession } from "../../types";

export interface InputTargetScope { sessionId: string; epoch: number }
export type InputTargetSyncStatus = "loading" | "ready" | "error";
export interface InputTargetSelection {
  targetSessions: string[];
  visibleCharacters: string[];
  responseCharacters: string[];
}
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
export interface InputTargetEnvironment {
  scope: InputTargetScope;
  roster: AgentRosterSnapshot;
  subagents: SubagentTargetSnapshot;
  mainIdentity: MainAgentIdentityDto | null;
  identitySessionId: string;
}
export interface InputTargetResolution {
  selection: InputTargetSelection;
  changed: boolean;
  blockedReason: string | null;
  changeReasons: string[];
}
export interface InputTargetOption { id: string; name: string }
export interface UseInputTargetSelectionOptions {
  sessionId: string;
  environment: InputTargetEnvironment;
  readEnvironment: () => InputTargetEnvironment;
  onNotice: (notice: OperationNotice) => void;
}
export interface InputTargetController {
  selection: InputTargetSelection;
  targetOptions: InputTargetOption[];
  blockedReason: string | null;
  setTargetSessions: (next: string[] | ((previous: string[]) => string[])) => void;
  toggleAgentState: (name: string) => void;
  prepareSend: () => InputTargetSelection | null;
}
