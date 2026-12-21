import type {
  FileSnapshot, SessionInfo, MessageContent, LlmProfile, DynamicSandboxSpaceWithAvailability,
  TrashEntry, FileLock, ApprovalProfileState, ModalityType, HistoryRowLink,
} from "@origin/types";
import type { HistoryContentRowDto, HistorySkeletonResponseDto, HistoryPageResponseDto, HistoryResourcesResponseDto } from "@origin/features/chat/types";
import { toolCardLiveId } from "@origin/features/chat/toolCards";
import type { SessionFileChangesSummaryDto } from "@origin/features/sessionFileChanges/types";
import { getTextVersion } from "@origin/services/agentspaceApi";
import type { PreviewDraft, PreviewFile, PreviewSceneId, PreviewSession } from "../types";
import { createSeedSessions } from "../data/sessions";
import { createCatalog } from "../data/catalog";
import { createSeedFiles } from "../data/files";
import {
  DEFAULT_LOADED_TOOLSETS, DEMO_ASSETS, MAIN_SESSION_AGENTS, PREVIEW, PREVIEW_MEDIA_URLS, PREVIEW_MAIN_AGENT,
} from "../constants";
import { PreviewHttpError, PreviewValidationError } from "../transport/contracts";
import type { GoalSummary, GoalTodoSnapshot } from "@origin/features/sessionGoals/types";
import goalLabels from "../data/goalsLabels.json";
import labels from "../content/zh-CN.json";

interface StoredTrash { entry: TrashEntry; files: PreviewFile[] }
export class PreviewStore {
  readonly sessions: Map<string, PreviewSession>;
  readonly seedIds: ReadonlySet<string>;
  readonly files: Map<string, PreviewFile>;
  readonly trash = new Map<string, StoredTrash>();
  readonly drafts = new Map<string, PreviewDraft>();
  readonly locks: FileLock[] = [];
  profiles: LlmProfile[];
  spaces: DynamicSandboxSpaceWithAvailability[];
  references: Record<"approval" | "metadata" | "toolchain" | ModalityType, string | null>;
  maxToolTurns: number | null = null;
  private sequence = 0;
  private readonly emptyTemplate: PreviewSession;
  private readonly liveIdsByHistoryRow = new WeakMap<HistoryContentRowDto, string>();
  constructor(readonly scene: PreviewSceneId) {
    const sessions = createSeedSessions();
    const empty = sessions.find((session) => session.info.id === PREVIEW.emptySession);
    if (!empty) throw new Error("Empty session seed is missing");
    this.emptyTemplate = structuredClone(empty);
    this.sessions = new Map(sessions.map((session) => [session.info.id, session]));
    this.seedIds = new Set(this.sessions.keys());
    PREVIEW_MEDIA_URLS.clear();
    for (const session of sessions) for (const item of session.media) {
      if (item.media_type !== "image") continue;
      PREVIEW_MEDIA_URLS.set(`${session.info.id}/${item.media_id}`, item.source_path?.endsWith("diagram.svg") ? DEMO_ASSETS.diagram : DEMO_ASSETS.cover);
    }
    this.files = new Map(createSeedFiles().map((file) => [file.path, file]));
    this.locks.push({ path: "reports/locked.md", recursive: false, owners: [{ owner_id: "preview-lock",
      session_id: PREVIEW.mainSession, character_name: "Research", round_id: "preview-round" }] });
    const catalog = createCatalog(); this.profiles = catalog.profiles; this.spaces = catalog.spaces;
    this.references = { approval: this.profiles[0]?.name ?? null, metadata: this.profiles[0]?.name ?? null,
      toolchain: this.profiles[0]?.name ?? null, image: this.profiles[1]?.name ?? null,
      audio: this.profiles[1]?.name ?? null, video: this.profiles[1]?.name ?? null };
  }
  nextId(prefix: string): string { return `${prefix}-${++this.sequence}`; }
  getGoalTodos(sessionId: string, goalId: string): GoalTodoSnapshot[] {
    const root = this.session(sessionId).goalState;
    const goal = root.goals.find((item) => item.id === goalId);
    if (!goal) throw new PreviewHttpError(404, "goal_not_found", "Preview goal does not exist", { goal_id: goalId });
    if (goal.status !== "running") return structuredClone(goal.final_todos);
    const todos = new Map(root.todos.map((item) => [item.id, item]));
    return goal.todo_ids.map((id) => {
      const item = todos.get(id);
      if (!item) throw new Error("Invalid preview goal association");
      return { todo_id: item.id, content: item.content, status: item.status, cancel_reason: item.cancel_reason };
    });
  }
  getGoalSummary(sessionId: string, goalId: string): GoalSummary {
    const goal = this.session(sessionId).goalState.goals.find((item) => item.id === goalId);
    if (!goal) throw new PreviewHttpError(404, "goal_not_found", "Preview goal does not exist", { goal_id: goalId });
    const todos = this.getGoalTodos(sessionId, goalId);
    return { id: goal.id, title: goal.title, status: goal.status, created_sequence: goal.created_sequence,
      started_at: goal.started_at, ended_at: goal.ended_at, todo_count: todos.length,
      completed_count: todos.filter((item) => item.status === "completed").length,
      cancelled_count: todos.filter((item) => item.status === "cancelled").length };
  }
  goalSummary(id: string): import("@origin/features/sessionGoals/types").SessionGoalsSummary {
    const session = this.session(id), root = session.goalState;
    const active = root.active_goal_id === null ? null : this.getGoalSummary(id, root.active_goal_id);
    const count = (status: string) => root.todos.filter((item) => item.status === status).length;
    const journal = root.journal[root.journal.length - 1];
    return { session_id: id, revision: root.revision,
      todo_counts: { pending: count("pending"), in_progress: count("in_progress"), completed: count("completed"), cancelled: count("cancelled") },
      goal_count: root.goals.length, active_goal: active,
      latest_journal_sequence: journal?.sequence ?? null, latest_journal_at: journal?.timestamp ?? null,
      readonly: session.info.status === "archived" || root.continuation_session_id !== null,
      continuation_session_id: root.continuation_session_id,
      continuation_available: root.continuation_session_id === null ? null : this.sessions.has(root.continuation_session_id),
      waiting_for_cron: active !== null && session.cronTasks.some((task) => task.should_schedule && task.skip_agent_notify !== true),
    };
  }
  cancelGoal(sessionId: string, goalId: string): import("@origin/features/sessionGoals/types").GoalCancelResponse {
    const session = this.session(sessionId), root = session.goalState;
    const goal = root.goals.find((item) => item.id === goalId);
    if (!goal) throw new PreviewHttpError(404, "goal_not_found", "Preview goal does not exist", { goal_id: goalId });
    if (goal.status !== "running") return { session_id: sessionId, goal_id: goalId, revision: root.revision,
      changed: false, status: goal.status, interrupt: null };
    if (session.info.status === "archived" || root.continuation_session_id !== null) {
      throw new PreviewHttpError(403, "session_archived", "Preview goal state is read-only");
    }
    if (root.active_goal_id !== goalId) throw new PreviewHttpError(409, "goal_not_running", "Preview goal is not active");
    goal.final_todos = this.getGoalTodos(sessionId, goalId);
    goal.status = "cancelled"; goal.close_reason = goalLabels.cancelledByUser;
    goal.ended_at = "2026-11-05T10:00:00+00:00";
    root.active_goal_id = null;
    root.revision++;
    root.journal.push({ sequence: root.next_sequence++, goal_id: goalId, kind: "closed",
      timestamp: goal.ended_at, actor: "system", note: goal.close_reason, before_todos: [], after_todos: goal.final_todos,
      before_title: null, after_title: null, before_objective: null, after_objective: null, before_order: [], after_order: [] });
    const busy = session.activity !== null;
    session.activity = null;
    return { session_id: sessionId, goal_id: goalId, revision: root.revision, changed: true, status: goal.status,
      interrupt: busy ? { accepted: true, status: "cancelled", session_id: sessionId, reason: "goal_cancel", error: null } : null };
  }
  session(id: string): PreviewSession {
    const session = this.sessions.get(id);
    if (!session) throw new PreviewHttpError(404, "session_not_found", "Preview session does not exist", { session_id: id });
    return session;
  }
  writable(id: string): PreviewSession {
    const session = this.session(id);
    if (session.info.status === "archived") throw new PreviewHttpError(403, "session_archived", "Archived preview session is read-only", { session_id: id });
    return session;
  }
  idle(id: string): PreviewSession {
    const session = this.writable(id);
    if (session.activity) throw new PreviewHttpError(409, "session_busy", "Preview response is still processing", { session_id: id });
    return session;
  }
  listSessions(): SessionInfo[] {
    const items = [...this.sessions.values()].filter((session) => !session.info.fixed_builtin);
    const byId = new Map(items.map((session) => [session.info.id, session.info]));
    const children = new Map(items.map((session) => [session.info.id, new Set<string>()]));
    for (const session of items) {
      for (const parentId of session.info.parents ?? []) {
        children.get(parentId)?.add(session.info.id);
      }
    }
    return items.map((session) => ({
      ...structuredClone(session.info),
      continuations: [...children.get(session.info.id)!].sort((left, right) => {
        const time = byId.get(left)!.created_at - byId.get(right)!.created_at;
        return time || (left < right ? -1 : left > right ? 1 : 0);
      }),
    }));
  }
  createSession(sources: string[] = []): PreviewSession {
    if (!Array.isArray(sources) || sources.some((id) => typeof id !== "string")) throw new PreviewValidationError([{ loc: ["body", "sources"], msg: "Expected source session identifiers", type: "list_type" }]);
    for (const id of sources) if (this.session(id).info.status !== "archived") throw new PreviewHttpError(409, "merge_source_not_archived", "Only archived sources can be continued", { source_id: id });
    const empty = structuredClone(this.emptyTemplate);
    empty.contextLimitMode = "rotate";
    empty.contextLimitRevision = 0;
    empty.usage = { version: 2, revision: 0, token_usage: 0, agents: { "main-agent": null } };
    const id = this.nextId("preview-session");
    empty.info = {
      id, title: sources.length ? labels.script.title : "", status: "active", created_at: PREVIEW.epochMs / 1000,
      parents: sources, parent: null, pinned: false, tags: [],
      fixed_builtin: false, loaded_toolsets_locked: false, loaded_toolsets: [...DEFAULT_LOADED_TOOLSETS],
    };
    empty.runtimeAgents = [...MAIN_SESSION_AGENTS];
    empty.variables.session_id = id;
    empty.goalState.session_id = id;
    this.sessions.set(id, empty);
    return empty;
  }
  appendMessage(
    id: string, role: "user" | "assistant" | "system", content: MessageContent, characterName: string,
    options: {
      displayStreamId?: string;
      visibleCharacters?: string[];
      responseCharacters?: string[] | null;
    } = {},
  ): HistoryContentRowDto {
    const session = this.session(id);
    const index = session.historyCount++;
    const row: HistoryContentRowDto = {
      row_id: `history:${index}:message`, history_index: index, row_kind: "message", role,
      character_name: characterName, is_system_status: false, content,
      content_excerpt: role === "user" && typeof content === "string" ? content.slice(0, 80) : null,
    };
    if (options.visibleCharacters !== undefined) row.visible_characters = options.visibleCharacters;
    if (options.responseCharacters !== undefined) row.response_characters = options.responseCharacters;
    if (role === "assistant" && options.displayStreamId) this.liveIdsByHistoryRow.set(row, options.displayStreamId);
    session.rows.push(row);
    this.syncMessageMedia(id, row);
    return row;
  }
  syncMessageMedia(id: string, row: HistoryContentRowDto, previousContent?: MessageContent): void {
    const session = this.session(id);
    const previous = session.media.filter((item) => item.history_index === row.history_index);
    session.media = session.media.filter((item) => item.history_index !== row.history_index);
    const blocks = Array.isArray(row.content) ? row.content : [];
    blocks.forEach((block, index) => {
      if (block.type === "text") return;
      const type = block.type === "image_url" ? "image" : block.type === "input_audio" ? "audio" : "video";
      const url = block.type === "image_url" ? block.image_url.url : block.type === "input_audio"
        ? `data:audio/${block.input_audio.format};base64,${block.input_audio.data}` : block.video_url.url;
      const available = url.startsWith("data:image/") || url.startsWith("data:audio/") || url.startsWith("data:video/")
        || url.startsWith(`blob:${location.origin}/`) || Object.values(DEMO_ASSETS).some((asset) => url === asset);
      const formerBlock = Array.isArray(previousContent) ? previousContent[index] : undefined;
      const samePayload = block.type === "image_url" && formerBlock?.type === "image_url"
        ? block.image_url.url === formerBlock.image_url.url
        : block.type === "video_url" && formerBlock?.type === "video_url"
          ? block.video_url.url === formerBlock.video_url.url
          : block.type === "input_audio" && formerBlock?.type === "input_audio"
            && block.input_audio.data === formerBlock.input_audio.data && block.input_audio.format === formerBlock.input_audio.format;
      const old = samePayload ? previous.find((item) => item.block_index === index && item.media_type === type) : undefined;
      const mediaId = old?.media_id ?? `1${(++this.sequence).toString(16).padStart(31, "0")}`;
      PREVIEW_MEDIA_URLS.set(`${id}/${mediaId}`, available ? url : "");
      session.media.push({ media_id: mediaId, history_index: row.history_index, block_index: index, media_type: type,
        role: row.role === "assistant" ? "assistant" : row.role === "system" ? "system" : "user",
        character_name: row.character_name ?? null, source_path: old?.source_path ?? null, tool_call_id: null,
        media_policy: old?.media_policy ?? "auto", has_forward_description: old?.has_forward_description ?? false,
        mime_type: url.startsWith("data:") ? url.slice(5, url.indexOf(";")) : type === "image" ? "image/svg+xml" : null,
        inline_payload_chars: url.startsWith("data:") ? url.slice(url.indexOf(",") + 1).length : null, preview_available: available });
    });
    const retained = new Set(session.media.map((item) => item.media_id));
    for (const item of previous) if (!retained.has(item.media_id)) PREVIEW_MEDIA_URLS.delete(`${id}/${item.media_id}`);
  }
  appendTool(id: string, toolId: string, result: string, characterName = PREVIEW_MAIN_AGENT): HistoryContentRowDto {
    const session = this.session(id);
    const index = session.historyCount; session.historyCount += 2;
    const row: HistoryContentRowDto = {
      row_id: `history:${index}:tool:0`, history_index: index, row_kind: "tool_card", role: "assistant",
      character_name: characterName, tool_index: 0, tool_call_id: toolId, is_system_status: false, content: "",
      tool_card: { tool_call_id: toolId, tool_name: "Write", request_args: { path: "ws:reports/brief.md", content: result },
        status: "succeeded", result_content: result, result_history_index: index + 1, is_error: false },
    };
    this.liveIdsByHistoryRow.set(row, toolCardLiveId(toolId));
    session.rows.push(row);
    session.revision += 1;
    const changed = session.changes.find((item) => item.path === "ws:reports/brief.md");
    if (changed) {
      changed.operation_count += 1; changed.last_revision = session.revision;
      changed.last_operation = "modify"; changed.last_tool_name = "Write"; changed.last_operated_at = PREVIEW.timestamp;
    } else session.changes.push({ path: "ws:reports/brief.md", kind: "file", display_state: "created", created_by_session: true,
      operation_count: 1, last_revision: session.revision, last_operation: "create", last_tool_name: "Write",
      last_operated_at: PREVIEW.timestamp, actors: [{ session_id: id, character_name: characterName }], source_path: null, destination_path: null });
    return row;
  }
  skeleton(id: string, start: number): HistorySkeletonResponseDto {
    const session = this.session(id);
    const source = session.rows.filter((row) => row.history_index >= start);
    const links: HistoryRowLink[] = [];
    const rows = source.map((row) => {
      const liveId = this.liveIdsByHistoryRow.get(row);
      if (liveId) links.push({ live_id: liveId, history_row_id: row.row_id });
      return {
        row_id: row.row_id, history_index: row.history_index, row_kind: row.row_kind, role: row.role,
        character_name: row.character_name, tool_index: row.tool_index, tool_call_id: row.tool_call_id,
        is_system_status: row.is_system_status, content_excerpt: row.content_excerpt,
      };
    });
    return { session_id: id, start_index: start, history_count: session.historyCount, row_count: rows.length,
      rows, live_history_links: links };
  }
  page(id: string, start: number, limit: number): HistoryPageResponseDto {
    const session = this.session(id);
    const end = Math.max(start, Math.min(start + limit, session.historyCount));
    const inRange = (index: number) => index >= start && index < end;
    const rows = session.rows.filter((row) => {
      const resultIndex = row.tool_card?.result_history_index;
      return inRange(row.history_index) || (resultIndex != null && inRange(resultIndex));
    });
    return { session_id: id, start_index: start, end_index: end, history_count: session.historyCount,
      rows: structuredClone(rows) };
  }
  resources(id: string): HistoryResourcesResponseDto {
    const session = this.session(id);
    const hasContent = session.media.length > 0;
    return { session_id: id, history_count: session.historyCount,
      images: session.media.filter((item) => item.media_type === "image" && item.preview_available).map((item) => ({
        resource_id: item.media_id, url: PREVIEW_MEDIA_URLS.get(`${id}/${item.media_id}`) ?? DEMO_ASSETS.cover,
        alt: item.source_path ?? labels.ui.exportTitle,
      })),
      downloads: hasContent ? [{ resource_id: "preview-report", url: DEMO_ASSETS.site, filename: "preview-report.html", size: 2048 }] : [] };
  }
  summary(id: string): SessionFileChangesSummaryDto {
    const session = this.session(id);
    return { session_id: id, revision: session.revision,
      file_count: session.changes.filter((item) => item.kind === "file").length,
      directory_count: session.changes.filter((item) => item.kind === "directory").length,
      operation_count: session.changes.reduce((sum, item) => sum + item.operation_count, 0),
      last_operated_at: session.changes.length ? PREVIEW.timestamp : null };
  }
  invalidateUsage(id: string): void {
    const session = this.session(id);
    session.usage = { ...session.usage, revision: session.usage.revision + 1,
      agents: Object.fromEntries([...new Set([...Object.keys(session.usage.agents),
        ...(session.runtimeAgents.length ? session.runtimeAgents : [PREVIEW_MAIN_AGENT])])].map((name) => [name, null])) };
  }
  trim(id: string, keep: number): void {
    const session = this.session(id);
    session.rows = session.rows.filter((row) => row.history_index < keep && (!row.tool_card || (row.tool_card.result_history_index ?? keep) < keep));
    session.historyCount = keep;
    session.media = session.media.filter((item) => item.history_index < keep);
    this.invalidateUsage(id);
  }
  deleteAt(id: string, index: number): void {
    const session = this.idle(id);
    const row = session.rows.find((item) => item.history_index === index || item.tool_card?.result_history_index === index);
    if (!Number.isSafeInteger(index) || index < 0) throw new PreviewValidationError([{ loc: ["query", "index"], msg: "Invalid message index", type: "greater_than_equal" }]);
    if (!row) throw new PreviewHttpError(400, "message_delete_rejected", "Message does not exist", { session_id: id, message_index: index });
    const removed = [row.history_index];
    if (row.tool_card?.result_history_index != null) removed.push(row.tool_card.result_history_index);
    session.rows = session.rows.filter((item) => item !== row);
    session.media = session.media.filter((item) => !removed.includes(item.history_index));
    for (const item of session.rows) {
      const shift = removed.filter((value) => value < item.history_index).length;
      item.history_index -= shift;
      item.row_id = item.row_kind === "tool_card" ? `history:${item.history_index}:tool:0` : `history:${item.history_index}:message`;
      if (item.tool_card?.result_history_index != null) item.tool_card.result_history_index -= removed.filter((value) => value < item.tool_card!.result_history_index!).length;
    }
    for (const item of session.media) item.history_index -= removed.filter((value) => value < item.history_index).length;
    session.historyCount -= removed.length;
    this.invalidateUsage(id);
  }
  profileState(name: string | null): ApprovalProfileState {
    const profile = this.profiles.find((item) => item.name === name);
    return { profile_name: name, model: profile?.model ?? null, available: !!profile };
  }
  filePath(input: string): string {
    if (typeof input !== "string") throw new PreviewValidationError([{ loc: ["body", "path"], msg: "Expected a path string", type: "string_type" }]);
    const normalized = input.replace(/^ws:/, "");
    if (normalized.includes("\\") || normalized.includes(":") || normalized.startsWith("/") || normalized.split("/").includes("..")) throw new PreviewHttpError(400, "invalid_path", "Invalid virtual path", { path: input });
    return normalized.replace(/\/$/, "");
  }
  async snapshot(path: string): Promise<FileSnapshot> {
    const normalized = this.filePath(path);
    const item = this.files.get(normalized);
    if (!item) throw new PreviewHttpError(404, "not_found", "Virtual file does not exist", { path: normalized });
    if (item.kind !== "file") throw new PreviewHttpError(415, "not_text", "Target is not a text file", { path: normalized });
    return { path: item.path, content: item.content, version: await getTextVersion(item.content),
      size: new TextEncoder().encode(item.content).length, modified_ns: PREVIEW.epochMs * 1000000 };
  }
}
export function createPreviewStore(scene: PreviewSceneId): PreviewStore { return new PreviewStore(scene); }
