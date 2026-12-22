import type {
  ApprovalMode, AskRequest, ConfirmRequest, CronTask, DynamicEndpoint, LlmProfile,
  MainSessionActivitySnapshot, MessageContent, SessionInfo, ShellInfo, SubagentSession,
  TaskProgress, WSMessage, DynamicSandboxSpaceWithAvailability, TokenUsageRecord,
} from "@origin/types";
import type { HistoryContentRowDto } from "@origin/features/chat/types";
import type { GoalDetailInfo, GoalJournalEntry, GoalTodoSnapshot, SessionTodoItem } from "@origin/features/sessionGoals/types";
import type { SessionMediaItemDto } from "@origin/features/sessionMedia/types";
import type { SessionFileChangeEntryDto } from "@origin/features/sessionFileChanges/types";
import type { SessionVariablePoolResponseDto } from "@origin/features/sessionVariables/types";
import type { ContextLimitMode } from "@origin/features/sessionContextLimit/types";
import type { TabId } from "@origin/features/tabs/registry";
import type { PreviewStore } from "./runtime/store";
import type { PreviewEvents } from "./runtime/events";

export type PreviewSceneId = "showcase" | "empty" | "multi" | "approval" | "question" | "archived" | "visual" | "onboarding";
export interface PreviewOptions {
  scene: PreviewSceneId;
  tab: TabId;
  sessionId: string;
  controls: boolean;
  editor: boolean;
}
export interface PreviewScene { id: PreviewSceneId; label: string; sessionId: string }
export type PreviewSessionInfo = Omit<SessionInfo, "continuations"> & {
  fixed_builtin: boolean;
  loaded_toolsets_locked: boolean;
  loaded_toolsets: string[];
};
export interface PreviewGoalRecord extends Omit<GoalDetailInfo, "todo_counts"> {
  todo_ids: string[];
  final_todos: GoalTodoSnapshot[];
}
export interface PreviewGoalsData {
  session_id: string;
  revision: number;
  next_sequence: number;
  todos: SessionTodoItem[];
  goals: PreviewGoalRecord[];
  journal: GoalJournalEntry[];
  active_goal_id: string | null;
  continuation_session_id: string | null;
  incoming_transfer_id: string | null;
  outgoing_transfer_id: string | null;
}
export interface PreviewSession {
  info: PreviewSessionInfo;
  rows: HistoryContentRowDto[];
  historyCount: number;
  profileName: string;
  approvalMode: ApprovalMode;
  contextLimitMode: ContextLimitMode;
  contextLimitRevision: number;
  /** Read-only runtime roster projection; it is never persisted in SessionInfo. */
  runtimeAgents: string[];
  activity: MainSessionActivitySnapshot | null;
  usage: TokenUsageRecord;
  media: SessionMediaItemDto[];
  changes: SessionFileChangeEntryDto[];
  revision: number;
  variables: SessionVariablePoolResponseDto;
  shells: ShellInfo[];
  cronTasks: CronTask[];
  subagents: Record<string, SubagentSession>;
  subagentPublicationSequence: number;
  taskProgress: Record<string, TaskProgress>;
  endpoints: DynamicEndpoint[];
  confirm: ConfirmRequest | null;
  ask: AskRequest | null;
  goalState: PreviewGoalsData;
}
export interface PreviewCatalog {
  profiles: LlmProfile[];
  spaces: DynamicSandboxSpaceWithAvailability[];
}
export interface PreviewDraft {
  streamId: string;
  author: string;
  content: string;
  reasoning: string;
  visibleCharacters: string[];
  responseCharacters: string[] | null;
}
export interface PreviewUserInput {
  content: MessageContent;
  clientMessageId?: string;
  profileName?: string;
  characterName?: string;
  requireToolCall?: boolean;
  regenerate?: boolean;
  visibleCharacters?: string[];
  responseCharacters?: string[];
}
export interface PreviewFile { path: string; kind: "file" | "dir"; content: string }
export interface PreviewFault { code: string; message: string; path?: string }
export interface PreviewRuntime {
  options: PreviewOptions;
  store: PreviewStore;
  events: PreviewEvents;
  pendingRequests: number;
  disposed: boolean;
  paused: boolean;
  blobs: Set<string>;
}
export interface PreviewController {
  readonly ready: Promise<void>;
  readonly scene: PreviewSceneId;
  readonly state: "preparing" | "ready" | "failed";
  readonly pendingRequests: number;
  reset: () => void;
  freeze: () => void;
  resume: () => void;
}
export interface PreviewSocketSink {
  sessionId: string;
  emit: (message: WSMessage) => void;
  terminate: (code: number) => void;
}
