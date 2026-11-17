export type ContextLimitMode = "rotate" | "compress";

export interface SessionContextLimitState {
  session_id: string;
  mode: ContextLimitMode;
  revision: number;
  editable: boolean;
}

export type ContextLimitReadStatus = "idle" | "loading" | "ready" | "error";
export type ContextLimitSaveOutcome = "idle" | "saving" | "uncertain";

export interface SessionContextLimitOptions {
  sessionId: string;
  ready: boolean;
  menuOpen: boolean;
  archived: boolean;
}

export interface UseSessionContextLimitState {
  state: SessionContextLimitState | null;
  loading: boolean;
  readFailed: boolean;
  saving: boolean;
  uncertain: boolean;
  error: string | null;
  canToggle: boolean;
  canRefresh: boolean;
  toggle: () => Promise<boolean>;
  refresh: () => Promise<boolean>;
  dismissError: () => void;
}
