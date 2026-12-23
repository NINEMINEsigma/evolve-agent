import { create } from "zustand";
import type {
  ChatMessage,
  HistoryRowLink,
  MainSessionActivitySnapshot,
  MainSessionActivitySource,
  MessageContent,
  SessionRuntimeStatus,
  ToolCardResult,
  UserMessageDeliveryEvent,
} from "../../types";
import type {
  ChatFollowMode,
  ChatHistoryPageError,
  ChatRenderRow,
  ChatScrollMetrics,
  ChatVisibleRange,
  HistoryResourcesResponseDto,
  HistorySkeletonResponseDto,
  HistorySkeletonRowDto,
  LiveChatRow,
  PendingChatMessage,
  PendingStreamFinish,
  RegenerateTrimPayload,
  StreamBatch,
} from "./types";
import { generateUUID } from "../../utils";
import { CHAT_MEASUREMENT_EPSILON_PX } from "../../constants/history";
import { isLongChatMessage } from "./messageCollapse";
import { applyReplyPartUpdates } from "./replyParts";
import { mergeToolCard, preferKnownHistoryToolResult, projectLinkedToolCard, toolCardLiveId } from "./toolCards";
import { STORAGE_KEYS } from "../../constants/storage";
import { isMessageVisible } from "./messageVisibility";
import { MAIN_INPUT_TARGET, INPUT_DELIVERY_TIMEOUT_MS, INPUT_DELIVERY_NOTICE_LIMIT,
  INPUT_DELIVERY_CHARACTER_LIMIT, INPUT_DELIVERY_PREVIEW_LIMIT } from "../../constants/inputTargets";
import { countInputMaterialCharacters, previewInputMaterial } from "../inputTargets/inputDeliveryMaterials";

export interface ChatRuntimeState {
  showSystemUserMessages: boolean;
  setShowSystemUserMessages: (show: boolean) => void;
  sessionId: string;
  generation: number;
  historyReloadRequired: boolean;
  invalidateHistory: (sessionId: string, liveCutoffVersion?: number) => number;
  skeleton: HistorySkeletonRowDto[];
  knownHistoryCount: number;
  lastUserHistoryIndex: number;
  skeletonLoading: boolean;
  skeletonError: string | null;
  historySyncError: string | null;
  contentByRowId: Record<string, ChatMessage>;
  loadedHistoryIndices: Set<number>;
  pageErrors: Record<string, ChatHistoryPageError>;
  initialReady: boolean;
  liveRows: LiveChatRow[];
  pendingStreamFinishes: Record<string, PendingStreamFinish>;
  streamHistoryLinks: Record<string, string>;
  liveVersion: number;
  currentStreamId: string | null;
  processing: boolean;
  requireToolCall: boolean;
  setRequireToolCall: (enabled: boolean) => void;
  clearRequireToolCall: (sessionId: string) => void;
  mainSessionActivity: MainSessionActivitySnapshot | null;
  draftHtml: string;
  draftText: string;
  pendingMessages: Record<string, PendingChatMessage>;
  followMode: ChatFollowMode;
  visibleRange: ChatVisibleRange;
  scrollMetrics: ChatScrollMetrics;
  rowHeights: Record<string, number>;
  atBottom: boolean;
  userHeightMutation: boolean;
  resources: HistoryResourcesResponseDto | null;
  resourcesLoading: boolean;
  resourcesError: string | null;

  beginSession: (sessionId: string, options?: { preservePendingMessages?: boolean }) => number;
  resetSession: () => void;
  trimHistoryForRegeneration: (trim: RegenerateTrimPayload) => number;
  cancelOptimisticMainSessionActivity: (activityId: string) => void;
  setSkeletonLoading: (loading: boolean) => void;
  setSkeletonError: (error: string | null) => void;
  setHistorySyncError: (error: string | null) => void;
  replaceSkeleton: (snapshot: HistorySkeletonResponseDto) => void;
  appendSkeleton: (snapshot: HistorySkeletonResponseDto) => void;
  mergeHistoryPage: (messages: ChatMessage[], startIndex: number, endIndex: number) => void;
  toggleMessageCollapse: (id: string) => void;
  linkLiveHistory: (links: readonly HistoryRowLink[]) => void;
  setPageError: (error: ChatHistoryPageError | null) => void;
  clearCanonicalContent: () => void;
  setInitialReady: (ready: boolean) => void;
  appendLiveMessage: (message: ChatMessage, streaming?: boolean, historyRowId?: string) => number;
  upsertLiveToolCall: (toolCallId: string, toolName: string | undefined, args: Record<string, unknown> | undefined, characterName?: string) => void;
  completeLiveToolCall: (toolCallId: string, toolName: string | undefined, result: ToolCardResult, characterName?: string) => void;
  discardLiveToolCalls: (toolCallIds: string[], sessionId: string) => void;
  applyStreamBatch: (batch: StreamBatch) => void;
  queueStreamFinish: (streamId: string, content?: string, metrics?: import("../../types").MessageMetrics, finishReason?: string) => void;
  finishStream: (streamId: string, content?: string, metrics?: import("../../types").MessageMetrics, visibleAtFinish?: boolean, finishReason?: string, options?: { discard?: boolean }) => void;
  clearLive: () => void;
  beginOptimisticMainSessionActivity: (localId: string, source: MainSessionActivitySource) => void;
  placeProvisionalActivityAfterUser: () => void;
  reconcileMainSessionActivity: (status: SessionRuntimeStatus) => void;
  clearMainSessionActivityPlaceholders: () => void;
  setProcessing: (processing: boolean) => void;
  setDraft: (html: string, text: string) => void;
  addPendingMessage: (clientMessageId: string, content: MessageContent, targetSessions: string[]) => void;
  markPendingMessageSent: (clientMessageId: string) => void;
  applyUserMessageDelivery: (event: UserMessageDeliveryEvent) => void;
  removePendingMessages: (ids: string[]) => void;
  discardPendingMessages: (ids: string[]) => void;
  expirePendingDeliveries: (now: number) => void;
  markPendingDeliveriesUnknown: () => void;
  dismissPendingDelivery: (clientMessageId: string) => void;
  clearPendingMessages: () => void;
  setFollowMode: (mode: ChatFollowMode) => void;
  setVisibleRange: (range: ChatVisibleRange) => void;
  setScrollMetrics: (metrics: ChatScrollMetrics) => void;
  mergeRowHeights: (entries: Array<{ id: string; height: number }>) => void;
  removeRowHeights: (ids: string[]) => void;
  setAtBottom: (atBottom: boolean) => void;
  beginUserHeightMutation: () => void;
  finishUserHeightMutation: (atBottom: boolean) => void;
  setResourcesLoading: (loading: boolean) => void;
  setResources: (resources: HistoryResourcesResponseDto | null) => void;
  setResourcesError: (error: string | null) => void;
}

export function isPendingDeliveryMaterialProtected(message: PendingChatMessage): boolean {
  return message.targetSessions.some((id) => message.targetOutcomes[id].status === "pending")
    || (message.targetOutcomes[MAIN_INPUT_TARGET]?.status === "accepted" && message.mainConsumption === "waiting");
}
export function selectPendingMessageCount(state: Pick<ChatRuntimeState, "pendingMessages">, targetId: string): number {
  return Object.values(state.pendingMessages).filter((item) => item.targetSessions.includes(targetId)
    && isPendingDeliveryMaterialProtected(item)).length;
}
export function selectInputDeliveryNotices(state: Pick<ChatRuntimeState, "pendingMessages">, targetId: string): Array<[string, PendingChatMessage]> {
  return Object.entries(state.pendingMessages).filter(([, item]) => item.targetSessions.includes(targetId) && !item.noticeDismissed
    && (item.mainConsumption === "unknown" || item.targetSessions.some((id) =>
      item.targetOutcomes[id].status === "rejected" || item.targetOutcomes[id].status === "unknown")));
}
function settlePendingMessages(messages: Record<string, PendingChatMessage>): Record<string, PendingChatMessage> {
  const next = { ...messages };
  const terminal: Array<[string, PendingChatMessage]> = [];
  for (const [id, item] of Object.entries(next)) {
    const allAccepted = item.targetSessions.every((target) => item.targetOutcomes[target].status === "accepted");
    if ((allAccepted && (item.mainConsumption === "confirmed" || item.mainConsumption === "not_applicable"))
      || (item.noticeDismissed && !isPendingDeliveryMaterialProtected(item))) {
      delete next[id];
      continue;
    }
    if (isPendingDeliveryMaterialProtected(item)) continue;
    const targetOutcomes = Object.fromEntries(item.targetSessions.map((target) => {
      const outcome = item.targetOutcomes[target];
      return [target, { ...outcome, reason: outcome.reason?.slice(0, INPUT_DELIVERY_PREVIEW_LIMIT) ?? null }];
    }));
    let normalized = { ...item, targetOutcomes,
      materialTruncated: item.materialTruncated || item.targetSessions.some((target) =>
        (item.targetOutcomes[target].reason?.length ?? 0) > INPUT_DELIVERY_PREVIEW_LIMIT) };
    const overhead = normalized.contentPreview.length + normalized.targetSessions.reduce((total, target) =>
      total + target.length + (targetOutcomes[target].reason?.length ?? 0), 0);
    if (normalized.materialCharacters + overhead > INPUT_DELIVERY_CHARACTER_LIMIT) {
      normalized = { ...normalized, content: null, materialCharacters: 0, materialTruncated: true };
    }
    next[id] = normalized;
    terminal.push([id, normalized]);
  }
  terminal.sort((left, right) => left[1].timestamp - right[1].timestamp);
  const weight = (item: PendingChatMessage) => item.materialCharacters + item.contentPreview.length
    + item.targetSessions.reduce((total, target) => total + target.length + (item.targetOutcomes[target].reason?.length ?? 0), 0);
  let characters = terminal.reduce((total, [, item]) => total + weight(item), 0);
  while (terminal.length > INPUT_DELIVERY_NOTICE_LIMIT || characters > INPUT_DELIVERY_CHARACTER_LIMIT) {
    const oldest = terminal.shift();
    if (!oldest) break;
    characters -= weight(oldest[1]);
    delete next[oldest[0]];
  }
  return next;
}

const initialState = {
  sessionId: "",
  generation: 0,
  historyReloadRequired: false,
  skeleton: [] as HistorySkeletonRowDto[],
  knownHistoryCount: 0,
  lastUserHistoryIndex: -1,
  skeletonLoading: false,
  skeletonError: null as string | null,
  historySyncError: null as string | null,
  contentByRowId: {} as Record<string, ChatMessage>,
  loadedHistoryIndices: new Set<number>(),
  pageErrors: {} as Record<string, ChatHistoryPageError>,
  initialReady: false,
  liveRows: [] as LiveChatRow[],
  pendingStreamFinishes: {} as Record<string, PendingStreamFinish>,
  streamHistoryLinks: {} as Record<string, string>,
  liveVersion: 0,
  currentStreamId: null as string | null,
  processing: false,
  requireToolCall: false,
  mainSessionActivity: null as MainSessionActivitySnapshot | null,
  draftHtml: "",
  draftText: "",
  pendingMessages: {} as Record<string, PendingChatMessage>,
  followMode: "initializing" as ChatFollowMode,
  visibleRange: { startIndex: 0, endIndex: 0 },
  scrollMetrics: { scrollTop: 0, scrollHeight: 0, viewportHeight: 0 },
  rowHeights: {} as Record<string, number>,
  atBottom: true,
  userHeightMutation: false,
  resources: null as HistoryResourcesResponseDto | null,
  resourcesLoading: false,
  resourcesError: null as string | null,
};

const lastUserIndex = (rows: HistorySkeletonRowDto[], fallback = -1): number => {
  for (let index = rows.length - 1; index >= 0; index -= 1) {
    if (rows[index].row_kind === "message" && rows[index].role === "user") {
      return rows[index].history_index;
    }
  }
  return fallback;
};

const activityLiveId = (activityId: string): string => `activity:${activityId}`;

const isSemanticallyEmptyActivityRow = (row: LiveChatRow): boolean => {
  if (!row.activityPlaceholder) return false;
  const message = row.message;
  const contentEmpty = typeof message.content === "string"
    ? message.content.trim().length === 0
    : message.content.length === 0;
  const rawArgsEmpty = !message.toolArgsRawMap
    || Object.values(message.toolArgsRawMap).every((value) => !value);
  return contentEmpty
    && !message.reasoningContent?.trim()
    && !message.reasoningSummaryParts?.some((part) => part.trim())
    && !message.toolName
    && !message.toolArgs
    && rawArgsEmpty
    && !message.toolCard
    && !message.imageMarkdown
    && !message.downloadInfo
    && !message.isSystemStatus;
};

function mergeHistoryLinks(
  previous: Record<string, string>,
  incoming: readonly HistoryRowLink[],
): Record<string, string> {
  if (!incoming.length) return previous;
  const byLive = new Map(Object.entries(previous));
  const byHistory = new Map([...byLive].map(([liveId, rowId]) => [rowId, liveId]));
  let changed = false;
  let conflict = false;
  for (const { live_id: liveId, history_row_id: rowId } of incoming) {
    if (!liveId.trim() || !rowId.trim()) {
      conflict = true;
      continue;
    }
    const currentRow = byLive.get(liveId);
    if (currentRow === rowId) continue;
    if (currentRow !== undefined || byHistory.has(rowId)) {
      conflict = true;
      continue;
    }
    byLive.set(liveId, rowId);
    byHistory.set(rowId, liveId);
    changed = true;
  }
  if (conflict) console.error("Conflicting history row links");
  return changed ? Object.fromEntries(byLive) : previous;
}

function projectLinkedMessage(canonical: ChatMessage | undefined, live: LiveChatRow | undefined): ChatMessage | null {
  if (!live) return canonical ?? null;
  if (!canonical) return live.message;
  const message = live.streaming && !isSemanticallyEmptyActivityRow(live)
    ? { ...live.message, id: canonical.id, messageIndex: canonical.messageIndex }
    : projectLinkedToolCard(canonical, live.message);
  const collapsed = live.collapseManuallyChanged
    ? live.message.collapsed
    : canonical.collapsed ?? (live.preserveExpanded ? false : message.collapsed);
  return message.collapsed === collapsed ? message : { ...message, collapsed };
}

export function selectChatRenderRows(state: ChatRuntimeState): ChatRenderRow[] {
  const liveById = new Map(state.liveRows.map((row) => [row.id, row]));
  const liveIdByHistoryId = new Map<string, string>();
  const renderedLiveIds = new Set<string>();
  for (const [liveId, historyRowId] of Object.entries(state.streamHistoryLinks)) {
    liveIdByHistoryId.set(historyRowId, liveId);
  }
  const errorsByIndex = new Map<number, ChatHistoryPageError>();
  for (const error of Object.values(state.pageErrors)) {
    for (let index = error.startIndex; index < error.endIndex; index += 1) {
      if (!errorsByIndex.has(index)) errorsByIndex.set(index, error);
    }
  }

  const rows: ChatRenderRow[] = state.skeleton.map((skeleton) => {
    const liveId = liveIdByHistoryId.get(skeleton.row_id);
    const live = liveId === undefined ? undefined : liveById.get(liveId);
    if (live) renderedLiveIds.add(live.id);
    const canonicalMessage = state.contentByRowId[skeleton.row_id];
    const message = projectLinkedMessage(canonicalMessage, live);
    return {
      renderId: live?.renderId || liveId || skeleton.row_id,
      historyRowId: skeleton.row_id,
      historyIndex: skeleton.history_index,
      skeleton,
      message,
      streaming: Boolean(live?.streaming),
      frozen: Boolean(live?.frozen),
      canonical: Boolean(canonicalMessage),
      pageError: errorsByIndex.get(skeleton.history_index) ?? null,
      liveId: live?.id || null,
      activityPlaceholder: live?.activityPlaceholder,
      preserveExpanded: live?.preserveExpanded,
    };
  });

  for (const live of state.liveRows) {
    if (renderedLiveIds.has(live.id)) continue;
    rows.push({
      renderId: live.renderId || live.id,
      historyRowId: null,
      historyIndex: null,
      skeleton: null,
      message: live.message,
      streaming: live.streaming,
      frozen: live.frozen,
      canonical: false,
      pageError: null,
      liveId: live.id,
      activityPlaceholder: live.activityPlaceholder,
      preserveExpanded: live.preserveExpanded,
    });
  }
  return rows.filter((row) => isMessageVisible(
    row.skeleton?.role ?? row.message?.role ?? "",
    row.skeleton ? row.skeleton.character_name : row.message?.characterName,
    state.showSystemUserMessages,
  ));
}

type ActivityStreamState = Pick<
  ChatRuntimeState,
  | "liveRows"
  | "skeleton"
  | "rowHeights"
  | "streamHistoryLinks"
  | "pendingStreamFinishes"
  | "currentStreamId"
  | "mainSessionActivity"
>;

const resolveActivityStreamRow = (
  state: ActivityStreamState,
  streamId: string,
  characterName: string | undefined,
  version: number,
): ActivityStreamState => {
  const exact = state.liveRows.find((row) => row.id === streamId);
  if (exact) {
    return {
      ...state,
      currentStreamId: streamId,
      liveRows: state.liveRows.map((row) => row.id === streamId
        ? {
            ...row,
            activityId: state.mainSessionActivity?.activity_id ?? row.activityId,
            provisional: state.mainSessionActivity ? false : row.provisional,
            message: {
              ...row.message,
              characterName: characterName ?? row.message.characterName,
            },
          }
        : row),
    };
  }

  const activity = state.mainSessionActivity;
  const authoritativeStream = activity?.stream_id || null;
  const canAdoptPlaceholder = !authoritativeStream || authoritativeStream === streamId;
  const candidate = canAdoptPlaceholder
    ? state.liveRows.find((row) => row.activityPlaceholder
        && row.streaming
        && (row.provisional || !activity || row.activityId === activity.activity_id))
    : undefined;
  const linkedHistoryRowId = state.streamHistoryLinks[streamId];
  const hasLinkedHistoryRow = linkedHistoryRowId !== undefined
    && state.skeleton.some((row) => row.row_id === linkedHistoryRowId);

  if (!candidate) {
    const message: ChatMessage = {
      role: "assistant",
      content: "",
      id: streamId,
      characterName: characterName ?? activity?.character_name ?? undefined,
    };
    return {
      ...state,
      currentStreamId: streamId,
      liveRows: [...state.liveRows, {
        id: streamId,
        renderId: streamId,
        version,
        message,
        streaming: true,
        frozen: false,
        activityId: activity?.activity_id,
        activityPlaceholder: Boolean(activity),
        provisional: false,
      }],
    };
  }

  const oldId = candidate.id;
  const rowHeights = { ...state.rowHeights };
  const streamHistoryLinks = { ...state.streamHistoryLinks };
  if (streamHistoryLinks[oldId] !== undefined) {
    if (linkedHistoryRowId === undefined) streamHistoryLinks[streamId] = streamHistoryLinks[oldId];
    delete streamHistoryLinks[oldId];
  }
  const useHistoryRenderId = hasLinkedHistoryRow && isSemanticallyEmptyActivityRow(candidate);
  if (useHistoryRenderId) {
    delete rowHeights[candidate.renderId || oldId];
  }
  const pendingStreamFinishes = { ...state.pendingStreamFinishes };
  if (pendingStreamFinishes[oldId] !== undefined) {
    pendingStreamFinishes[streamId] = {
      ...pendingStreamFinishes[oldId],
      streamId,
    };
    delete pendingStreamFinishes[oldId];
  }
  return {
    ...state,
    currentStreamId: streamId,
    rowHeights,
    streamHistoryLinks,
    pendingStreamFinishes,
    liveRows: state.liveRows.map((row) => row.id === oldId
      ? {
          ...row,
          id: streamId,
          renderId: useHistoryRenderId ? streamId : candidate.renderId || oldId,
          activityId: activity?.activity_id ?? row.activityId,
          provisional: false,
          message: {
            ...row.message,
            id: streamId,
            characterName: characterName ?? activity?.character_name ?? row.message.characterName,
          },
        }
      : row),
  };
};

function readShowSystemUserMessages(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEYS.SHOW_SYSTEM_USER_MESSAGES) !== "false";
  } catch {
    return true;
  }
}

export const useChatRuntimeStore = create<ChatRuntimeState>((set, get) => ({
  ...initialState,
  // 全局显示偏好不放入 initialState，切换或重置会话时保留。
  showSystemUserMessages: readShowSystemUserMessages(),
  setShowSystemUserMessages: (showSystemUserMessages) => {
    try {
      localStorage.setItem(STORAGE_KEYS.SHOW_SYSTEM_USER_MESSAGES, String(showSystemUserMessages));
    } catch {
      // 浏览器存储不可用时，本次页面内的切换仍然生效。
    }
    set({ showSystemUserMessages });
  },

  beginSession: (sessionId, options) => {
    const nextGeneration = get().generation + 1;
    set((state) => ({
      ...initialState,
      sessionId,
      generation: nextGeneration,
      historyReloadRequired: Boolean(sessionId),
      pendingMessages: options?.preservePendingMessages && sessionId && state.sessionId === sessionId
        ? state.pendingMessages : {},
      // 同会话历史重建保留当前选择；真正切换或初次进入才关闭。
      requireToolCall: Boolean(state.sessionId) && state.sessionId === sessionId
        ? state.requireToolCall : false,
      loadedHistoryIndices: new Set<number>(),
    }));
    return nextGeneration;
  },

  resetSession: () => {
    const nextGeneration = get().generation + 1;
    set({ ...initialState, generation: nextGeneration, loadedHistoryIndices: new Set<number>() });
  },

  trimHistoryForRegeneration: (trim) => {
    const state = get();
    const skeleton = state.skeleton.filter((row) => row.history_index < trim.keep_count);
    const skeletonById = new Map(skeleton.map((row) => [row.row_id, row]));
    const invalidToolRows = new Set<string>();
    const invalidToolIndices = new Set<number>();
    const hasRetainedResultIndex = (index: number | undefined): boolean => (
      index !== undefined && Number.isSafeInteger(index) && index >= 0 && index < trim.keep_count
    );
    const withUpdatedSuffix = (message: ChatMessage, row: HistorySkeletonRowDto): ChatMessage => (
      row.row_kind === "message" && row.role === "user" && row.history_index === trim.message_index
        ? {
            ...message,
            messageSuffix: trim.message_suffix ?? undefined,
            dynamicMessageSuffix: trim.dynamic_message_suffix ?? undefined,
          }
        : message
    );

    for (const row of skeleton) {
      if (row.row_kind !== "tool_card") continue;
      const message = state.contentByRowId[row.row_id];
      const card = message?.toolCard;
      if (message && (!card || card.request.toolCallId !== row.tool_call_id
        || (card.result && !hasRetainedResultIndex(card.result.historyIndex)))) {
        invalidToolRows.add(row.row_id);
      }
    }
    for (const live of state.liveRows) {
      const historyRowId = state.streamHistoryLinks[live.id];
      const row = skeletonById.get(historyRowId);
      if (!row || row.row_kind !== "tool_card") continue;
      const card = live.message.toolCard;
      const canonicalCard = state.contentByRowId[row.row_id]?.toolCard;
      if (!card || !row.tool_call_id || card.request.toolCallId !== row.tool_call_id
        || live.id !== toolCardLiveId(row.tool_call_id)) {
        invalidToolRows.add(row.row_id);
        continue;
      }
      // 实时工具结果通常没有索引，只能从同一调用的正典结果取得范围证据。
      if (card.result) {
        const resultIndex = card.result.historyIndex ?? (
          canonicalCard?.request.toolCallId === card.request.toolCallId
            ? canonicalCard.result?.historyIndex
            : undefined
        );
        if (!hasRetainedResultIndex(resultIndex)) invalidToolRows.add(row.row_id);
      }
    }

    const contentByRowId: Record<string, ChatMessage> = {};
    for (const row of skeleton) {
      if (invalidToolRows.has(row.row_id)) {
        invalidToolIndices.add(row.history_index);
        continue;
      }
      const message = state.contentByRowId[row.row_id];
      if (message) contentByRowId[row.row_id] = withUpdatedSuffix(message, row);
    }

    const liveRows: LiveChatRow[] = [];
    const streamHistoryLinks = Object.fromEntries(Object.entries(state.streamHistoryLinks).filter(
      ([, rowId]) => skeletonById.has(rowId) && !invalidToolRows.has(rowId),
    ));
    let keptActivityPlaceholder = false;
    for (const live of state.liveRows) {
      const historyRowId = state.streamHistoryLinks[live.id];
      const row = skeletonById.get(historyRowId);
      if (row && !invalidToolRows.has(row.row_id)) {
        liveRows.push({ ...live, message: withUpdatedSuffix(live.message, row) });
        streamHistoryLinks[live.id] = row.row_id;
      } else if (!keptActivityPlaceholder && state.mainSessionActivity
        && live.activityId === state.mainSessionActivity.activity_id
        && live.message.role === "assistant" && isSemanticallyEmptyActivityRow(live)) {
        liveRows.push(live);
        keptActivityPlaceholder = true;
      }
    }
    const retainedLiveIds = new Set(liveRows.map((row) => row.id));
    const pendingStreamFinishes = Object.fromEntries(
      Object.entries(state.pendingStreamFinishes).filter(([id]) => retainedLiveIds.has(id)),
    );
    const generation = state.generation + 1;
    const nextState: ChatRuntimeState = {
      ...state,
      generation,
      skeleton,
      historyReloadRequired: state.historyReloadRequired || !skeleton.some(
        (row) => row.history_index === trim.message_index && row.row_kind === "message" && row.role === "user",
      ),
      knownHistoryCount: trim.keep_count,
      lastUserHistoryIndex: trim.message_index,
      contentByRowId,
      liveRows,
      streamHistoryLinks,
      pendingStreamFinishes,
      currentStreamId: state.currentStreamId && retainedLiveIds.has(state.currentStreamId)
        ? state.currentStreamId : null,
      loadedHistoryIndices: new Set([...state.loadedHistoryIndices].filter(
        (index) => index < trim.keep_count && !invalidToolIndices.has(index),
      )),
      pageErrors: {},
      skeletonError: null,
      historySyncError: null,
      skeletonLoading: false,
      resources: null,
      resourcesLoading: false,
      resourcesError: null,
      liveVersion: state.liveVersion + 1,
      processing: true,
      followMode: state.followMode === "returning" ? "detached" : state.followMode,
    };
    const renderRows = selectChatRenderRows(nextState);
    const retainedRenderIds = new Set(renderRows.map((row) => row.renderId));
    nextState.rowHeights = Object.fromEntries(
      Object.entries(state.rowHeights).filter(([id]) => retainedRenderIds.has(id)),
    );
    const lastRow = Math.max(0, renderRows.length - 1);
    const startIndex = Math.max(0, Math.min(state.visibleRange.startIndex, lastRow));
    nextState.visibleRange = {
      startIndex,
      endIndex: Math.max(startIndex, Math.min(state.visibleRange.endIndex, lastRow)),
    };
    // 只提交一次，避免旧映射、旧正文与新骨架在中间状态混用。
    set(nextState);
    return generation;
  },

  cancelOptimisticMainSessionActivity: (activityId) => set((state) => {
    if (!activityId.startsWith("local:") || state.mainSessionActivity?.activity_id !== activityId) {
      return state;
    }
    const activityRows = state.liveRows.filter((row) => row.activityId === activityId);
    if (activityRows.some((row) => !row.provisional || !isSemanticallyEmptyActivityRow(row))
      || state.liveRows.some((row) => row.streaming && row.message.role === "assistant"
        && row.activityId !== activityId)) {
      return state;
    }
    const removedIds = new Set(activityRows.map((row) => row.id));
    const removedRenderIds = new Set(activityRows.map((row) => row.renderId || row.id));
    return {
      mainSessionActivity: null,
      processing: false,
      liveRows: state.liveRows.filter((row) => !removedIds.has(row.id)),
      currentStreamId: state.currentStreamId && removedIds.has(state.currentStreamId)
        ? null : state.currentStreamId,
      rowHeights: Object.fromEntries(
        Object.entries(state.rowHeights).filter(([id]) => !removedRenderIds.has(id)),
      ),
      streamHistoryLinks: Object.fromEntries(
        Object.entries(state.streamHistoryLinks).filter(([id]) => !removedIds.has(id)),
      ),
      pendingStreamFinishes: Object.fromEntries(
        Object.entries(state.pendingStreamFinishes).filter(([id]) => !removedIds.has(id)),
      ),
      liveVersion: state.liveVersion + (removedIds.size ? 1 : 0),
    };
  }),

  invalidateHistory: (sessionId, liveCutoffVersion) => {
    const state = get();
    if (!sessionId || state.sessionId !== sessionId) return state.generation;
    const cutoff = liveCutoffVersion ?? state.liveVersion;
    const liveRows = state.liveRows.filter((row) => row.version > cutoff);
    const freshIds = new Set(liveRows.map((row) => row.id));
    const freshRenderIds = new Set(liveRows.map((row) => row.renderId || row.id));
    const generation = state.generation + 1;
    const streamingRows = liveRows.filter((row) => row.streaming);
    set({
      generation,
      historyReloadRequired: true,
      skeleton: [],
      knownHistoryCount: 0,
      lastUserHistoryIndex: -1,
      skeletonLoading: true,
      skeletonError: null,
      historySyncError: null,
      contentByRowId: {},
      loadedHistoryIndices: new Set<number>(),
      pageErrors: {},
      initialReady: false,
      liveRows,
      streamHistoryLinks: Object.fromEntries(
        Object.entries(state.streamHistoryLinks).filter(([id]) => freshIds.has(id)),
      ),
      pendingStreamFinishes: Object.fromEntries(
        Object.entries(state.pendingStreamFinishes).filter(([id]) => freshIds.has(id)),
      ),
      rowHeights: Object.fromEntries(
        Object.entries(state.rowHeights).filter(([id]) => freshRenderIds.has(id)),
      ),
      currentStreamId: streamingRows.length ? streamingRows[streamingRows.length - 1].id : null,
      followMode: state.followMode === "returning" ? "detached" : state.followMode,
      visibleRange: { startIndex: 0, endIndex: 0 },
      scrollMetrics: { scrollTop: 0, scrollHeight: 0, viewportHeight: 0 },
      userHeightMutation: false,
      resources: null,
      resourcesLoading: false,
      resourcesError: null,
    });
    return generation;
  },

  setSkeletonLoading: (skeletonLoading) => set({ skeletonLoading }),
  setSkeletonError: (skeletonError) => set({ skeletonError }),
  setHistorySyncError: (historySyncError) => set({ historySyncError }),

  replaceSkeleton: (snapshot) => set((state) => ({
    skeleton: snapshot.rows,
    knownHistoryCount: snapshot.history_count,
    lastUserHistoryIndex: lastUserIndex(snapshot.rows),
    streamHistoryLinks: mergeHistoryLinks(state.streamHistoryLinks, snapshot.live_history_links ?? []),
    historyReloadRequired: false,
    skeletonLoading: false,
    skeletonError: null,
  })),

  appendSkeleton: (snapshot) => set((state) => {
    if (snapshot.start_index > state.knownHistoryCount || snapshot.history_count <= state.knownHistoryCount) return state;
    const rows = snapshot.rows.filter((row) => row.history_index >= state.knownHistoryCount);
    return {
      skeleton: rows.length ? [...state.skeleton, ...rows] : state.skeleton,
      knownHistoryCount: snapshot.history_count,
      lastUserHistoryIndex: lastUserIndex(rows, state.lastUserHistoryIndex),
      streamHistoryLinks: mergeHistoryLinks(state.streamHistoryLinks, snapshot.live_history_links ?? []),
    };
  }),

  mergeHistoryPage: (messages, startIndex, endIndex) => set((state) => {
    const contentByRowId = { ...state.contentByRowId };
    for (const message of messages) {
      const previous = contentByRowId[message.id];
      const merged = preferKnownHistoryToolResult(previous, message);
      contentByRowId[message.id] = previous?.collapsed !== undefined
        ? { ...merged, collapsed: previous.collapsed }
        : merged;
    }
    const loadedHistoryIndices = new Set(state.loadedHistoryIndices);
    for (let index = startIndex; index < endIndex; index += 1) loadedHistoryIndices.add(index);
    const pageErrors = Object.fromEntries(
      Object.entries(state.pageErrors).filter(([, error]) => {
        const end = Math.min(error.endIndex, state.knownHistoryCount);
        for (let index = error.startIndex; index < end; index += 1) {
          if (!loadedHistoryIndices.has(index)) return true;
        }
        return error.startIndex >= state.knownHistoryCount;
      }),
    );
    return { contentByRowId, loadedHistoryIndices, pageErrors };
  }),

  toggleMessageCollapse: (id) => set((state) => {
    const live = state.liveRows.find((row) => row.message.id === id || row.renderId === id
      || row.id === id || state.streamHistoryLinks[row.id] === id);
    const historyId = live ? state.streamHistoryLinks[live.id] ?? id : id;
    const canonical = state.contentByRowId[historyId];
    const displayed = projectLinkedMessage(canonical, live);
    if (!displayed) return state;
    const collapsed = displayed.collapsed === false;
    return {
      contentByRowId: canonical
        ? { ...state.contentByRowId, [historyId]: { ...canonical, collapsed } } : state.contentByRowId,
      liveRows: live
        ? state.liveRows.map((row) => row === live
          ? { ...row, message: { ...row.message, collapsed }, collapseManuallyChanged: true } : row)
        : state.liveRows,
    };
  }),

  linkLiveHistory: (links) => set((state) => {
    const streamHistoryLinks = mergeHistoryLinks(state.streamHistoryLinks, links);
    return streamHistoryLinks === state.streamHistoryLinks ? state : { streamHistoryLinks };
  }),

  setPageError: (error) => set((state) => {
    const pageErrors = { ...state.pageErrors };
    if (error) {
      const end = Math.min(error.endIndex, state.knownHistoryCount);
      for (let index = error.startIndex; index < end; index += 1) {
        if (!state.loadedHistoryIndices.has(index)) {
          pageErrors[error.key] = error;
          return { pageErrors };
        }
      }
      return state;
    } else {
      for (const key of Object.keys(pageErrors)) delete pageErrors[key];
    }
    return { pageErrors };
  }),

  clearCanonicalContent: () => set({
    contentByRowId: {},
    streamHistoryLinks: {},
    pendingStreamFinishes: {},
    loadedHistoryIndices: new Set<number>(),
    pageErrors: {},
    initialReady: false,
  }),

  setInitialReady: (initialReady) => set({ initialReady }),

  appendLiveMessage: (message, streaming = false, historyRowId) => {
    const version = get().liveVersion + 1;
    const id = message.id || generateUUID();
    set((state) => {
      if (state.liveRows.some((row) => row.id === id)) return state;
      const streamHistoryLinks = historyRowId
        ? mergeHistoryLinks(state.streamHistoryLinks, [{ live_id: id, history_row_id: historyRowId }])
        : state.streamHistoryLinks;
      return {
        liveVersion: version,
        streamHistoryLinks,
        liveRows: [...state.liveRows, {
          id,
          renderId: streamHistoryLinks[id] === historyRowId ? historyRowId : undefined,
          version,
          message,
          streaming,
          frozen: false,
        }],
        currentStreamId: streaming ? id : state.currentStreamId,
      };
    });
    return version;
  },

  upsertLiveToolCall: (toolCallId, toolName, args, characterName) => set((state) => {
    if (!toolCallId) return state;
    const id = toolCardLiveId(toolCallId);
    const index = state.liveRows.findIndex((row) => row.id === id);
    const current = index >= 0 ? state.liveRows[index] : undefined;
    const toolCard = mergeToolCard(current?.message.toolCard, {
      status: "running",
      request: { toolCallId, toolName, args },
    });
    const message: ChatMessage = {
      ...(current?.message || { id, role: "tool", content: "" }),
      id,
      role: "tool",
      content: `${characterName ? `${characterName} ` : ""}⚡ ${toolName || "tool"}`,
      toolName: toolName || current?.message.toolName,
      toolArgs: args || current?.message.toolArgs,
      characterName: characterName || current?.message.characterName,
      toolCard,
    };
    const version = state.liveVersion + (current ? 1 : 1);
    const row: LiveChatRow = {
      id,
      version,
      message,
      streaming: false,
      frozen: false,
    };
    return {
      liveVersion: version,
      liveRows: current
        ? state.liveRows.map((item, itemIndex) => itemIndex === index ? { ...item, ...row } : item)
        : [...state.liveRows, row],
    };
  }),

  completeLiveToolCall: (toolCallId, toolName, result, characterName) => set((state) => {
    if (!toolCallId) return state;
    const id = toolCardLiveId(toolCallId);
    const status = result.isError ? "failed" : "succeeded";
    const index = state.liveRows.findIndex((row) => row.id === id);
    const current = index >= 0 ? state.liveRows[index] : undefined;
    const existingCard = current?.message.toolCard;
    const toolCard = mergeToolCard(existingCard, {
      status,
      request: { toolCallId, toolName },
      result,
    });
    const message: ChatMessage = {
      ...(current?.message || { id, role: "tool", content: result.content }),
      id,
      role: "tool",
      content: result.content,
      toolName: toolName || current?.message.toolName,
      characterName: characterName || current?.message.characterName,
      toolCard,
      toolCallMeta: result.toolCallMeta,
      imageMarkdown: result.imageMarkdown,
      downloadInfo: result.downloadInfo,
      isError: result.isError,
    };
    const liveRows = current
      ? state.liveRows.map((item, itemIndex) => itemIndex === index
        ? { ...item, message, streaming: false, frozen: true, version: state.liveVersion + 1 }
        : item)
      : [...state.liveRows, { id, version: state.liveVersion + 1, message, streaming: false, frozen: true }];
    return { liveRows, liveVersion: state.liveVersion + 1 };
  }),

  discardLiveToolCalls: (toolCallIds, sessionId) => set((state) => {
    // 丢弃事件属于单次流式调用；迟到的跨会话事件不得删除当前会话的实时卡片。
    if (!sessionId || sessionId !== state.sessionId) return state;
    const discarded = new Set(toolCallIds.filter(Boolean).map(toolCardLiveId));
    if (!discarded.size) return state;
    const removed = new Set(
      state.liveRows.filter((row) => discarded.has(row.id)).map((row) => row.id),
    );
    if (!removed.size) return state;
    const rowHeights = { ...state.rowHeights };
    const streamHistoryLinks = { ...state.streamHistoryLinks };
    for (const row of state.liveRows) {
      if (!removed.has(row.id)) continue;
      delete rowHeights[row.renderId || row.id];
      delete streamHistoryLinks[row.id];
    }
    // 正典 History 内容的增删仍由 history_sync 与内容页负责：此处只清实时行及其映射/高度。
    return {
      liveRows: state.liveRows.filter((row) => !removed.has(row.id)),
      rowHeights,
      streamHistoryLinks,
      liveVersion: state.liveVersion + 1,
    };
  }),

  beginOptimisticMainSessionActivity: (localId, source) => set((state) => {
    if (state.mainSessionActivity || state.liveRows.some(
      (row) => row.streaming && row.message.role === "assistant",
    )) {
      return state.processing ? state : { processing: true };
    }
    const activityId = `local:${localId}`;
    const id = activityLiveId(activityId);
    const version = state.liveVersion + 1;
    const snapshot: MainSessionActivitySnapshot = {
      activity_id: activityId,
      revision: 0,
      source,
      phase: "queued",
      stream_id: null,
      character_name: null,
    };
    return {
      mainSessionActivity: snapshot,
      processing: true,
      liveVersion: version,
      liveRows: [...state.liveRows, {
        id,
        renderId: id,
        version,
        message: { role: "assistant", content: "", id },
        streaming: true,
        frozen: false,
        activityId,
        activityPlaceholder: true,
        provisional: true,
      }],
    };
  }),

  placeProvisionalActivityAfterUser: () => set((state) => {
    const provisionalRows = state.liveRows.filter(
      (row) => row.provisional && row.activityPlaceholder,
    );
    if (!provisionalRows.length) return state;
    const remainingRows = state.liveRows.filter(
      (row) => !(row.provisional && row.activityPlaceholder),
    );
    let lastUserIndex = -1;
    remainingRows.forEach((row, index) => {
      if (row.message.role === "user") lastUserIndex = index;
    });
    if (lastUserIndex < 0) return state;
    remainingRows.splice(lastUserIndex + 1, 0, ...provisionalRows);
    return { liveRows: remainingRows, liveVersion: state.liveVersion + 1 };
  }),

  reconcileMainSessionActivity: (status) => set((state) => {
    const incoming = status.activity ?? null;
    if (!status.processing && incoming === null) {
      const removedIds = state.liveRows
        .filter(isSemanticallyEmptyActivityRow)
        .map((row) => row.id);
      if (!removedIds.length && !state.mainSessionActivity && !state.processing) return state;
      const removed = new Set(removedIds);
      const rowHeights = { ...state.rowHeights };
      const streamHistoryLinks = { ...state.streamHistoryLinks };
      const pendingStreamFinishes = { ...state.pendingStreamFinishes };
      for (const id of removed) {
        delete rowHeights[id];
        delete streamHistoryLinks[id];
        delete pendingStreamFinishes[id];
      }
      return {
        mainSessionActivity: null,
        processing: false,
        liveRows: state.liveRows.filter((row) => !removed.has(row.id)),
        currentStreamId: state.currentStreamId && removed.has(state.currentStreamId)
          ? null : state.currentStreamId,
        rowHeights,
        streamHistoryLinks,
        pendingStreamFinishes,
        liveVersion: removed.size ? state.liveVersion + 1 : state.liveVersion,
      };
    }
    if (incoming === null) {
      return state.processing === status.processing
        ? state
        : { processing: status.processing };
    }

    const current = state.mainSessionActivity;
    if (
      current
      && current.activity_id === incoming.activity_id
      && current.revision > incoming.revision
    ) {
      return state.processing ? state : { processing: true };
    }
    if (
      current
      && current.activity_id === incoming.activity_id
      && current.revision === incoming.revision
      && current.phase === incoming.phase
      && current.stream_id === incoming.stream_id
      && current.character_name === incoming.character_name
    ) {
      return state.processing ? state : { processing: true };
    }

    let liveRows = state.liveRows;
    let rowHeights = state.rowHeights;
    let streamHistoryLinks = state.streamHistoryLinks;
    let pendingStreamFinishes = state.pendingStreamFinishes;
    const replacingActivity = current
      && !current.activity_id.startsWith("local:")
      && current.activity_id !== incoming.activity_id;
    if (replacingActivity) {
      const removed = new Set(
        liveRows.filter(isSemanticallyEmptyActivityRow).map((row) => row.id),
      );
      liveRows = liveRows.filter((row) => !removed.has(row.id));
      if (removed.size) {
        rowHeights = Object.fromEntries(
          Object.entries(rowHeights).filter(([id]) => !removed.has(id)),
        );
        streamHistoryLinks = Object.fromEntries(
          Object.entries(streamHistoryLinks).filter(([id]) => !removed.has(id)),
        );
        pendingStreamFinishes = Object.fromEntries(
          Object.entries(pendingStreamFinishes).filter(([id]) => !removed.has(id)),
        );
      }
    }
    const provisional = liveRows.find((row) => row.provisional && row.activityPlaceholder);
    if (provisional) {
      liveRows = liveRows.map((row) => row.id === provisional.id
        ? { ...row, activityId: incoming.activity_id, provisional: false }
        : row);
    }

    let next: ActivityStreamState = {
      liveRows,
      skeleton: state.skeleton,
      rowHeights,
      streamHistoryLinks,
      pendingStreamFinishes,
      currentStreamId: state.currentStreamId,
      mainSessionActivity: incoming,
    };

    if (incoming.stream_id) {
      next = resolveActivityStreamRow(
        next,
        incoming.stream_id,
        incoming.character_name ?? undefined,
        state.liveVersion + 1,
      );
    } else if (incoming.phase === "queued" || incoming.phase === "preparing") {
      const existing = next.liveRows.find((row) => row.activityPlaceholder
        && row.activityId === incoming.activity_id);
      if (!existing) {
        const id = activityLiveId(incoming.activity_id);
        next = {
          ...next,
          liveRows: [...next.liveRows, {
            id,
            renderId: id,
            version: state.liveVersion + 1,
            message: {
              role: "assistant",
              content: "",
              id,
              characterName: incoming.character_name ?? undefined,
            },
            streaming: true,
            frozen: false,
            activityId: incoming.activity_id,
            activityPlaceholder: true,
            provisional: false,
          }],
        };
      }
    } else {
      const removed = new Set(
        next.liveRows
          .filter((row) => row.activityId === incoming.activity_id
            && isSemanticallyEmptyActivityRow(row))
          .map((row) => row.id),
      );
      if (removed.size) {
        next = {
          ...next,
          liveRows: next.liveRows.filter((row) => !removed.has(row.id)),
          rowHeights: Object.fromEntries(
            Object.entries(next.rowHeights).filter(([id]) => !removed.has(id)),
          ),
          streamHistoryLinks: Object.fromEntries(
            Object.entries(next.streamHistoryLinks).filter(([id]) => !removed.has(id)),
          ),
          pendingStreamFinishes: Object.fromEntries(
            Object.entries(next.pendingStreamFinishes).filter(([id]) => !removed.has(id)),
          ),
          currentStreamId: next.currentStreamId && removed.has(next.currentStreamId)
            ? null : next.currentStreamId,
        };
      }
    }

    return {
      ...next,
      processing: true,
      liveVersion: state.liveVersion + 1,
    };
  }),

  clearMainSessionActivityPlaceholders: () => set((state) => {
    const removedIds = state.liveRows
      .filter(isSemanticallyEmptyActivityRow)
      .map((row) => row.id);
    const removed = new Set(removedIds);
    const rowHeights = { ...state.rowHeights };
    const streamHistoryLinks = { ...state.streamHistoryLinks };
    const pendingStreamFinishes = { ...state.pendingStreamFinishes };
    for (const id of removed) {
      delete rowHeights[id];
      delete streamHistoryLinks[id];
      delete pendingStreamFinishes[id];
    }
    return {
      mainSessionActivity: null,
      processing: false,
      liveRows: state.liveRows.filter((row) => !removed.has(row.id)),
      currentStreamId: state.currentStreamId && removed.has(state.currentStreamId)
        ? null : state.currentStreamId,
      rowHeights,
      streamHistoryLinks,
      pendingStreamFinishes,
      liveVersion: removed.size ? state.liveVersion + 1 : state.liveVersion,
    };
  }),

  applyStreamBatch: (batch) => set((state) => {
    const version = state.liveVersion + 1;
    const resolved = resolveActivityStreamRow(
      state,
      batch.streamId,
      batch.characterName,
      version,
    );
    const existing = resolved.liveRows.find((row) => row.id === batch.streamId);
    const base: ChatMessage = existing?.message ?? {
      role: "assistant",
      content: "",
      id: batch.streamId,
      characterName: batch.characterName,
    };
    const content = typeof base.content === "string" ? base.content : "";
    const mergedToolArgsRawMap = batch.toolArgsRawMap
      ? Object.entries(batch.toolArgsRawMap).reduce<Record<string, string>>((result, [key, value]) => {
          result[key] = (base.toolArgsRawMap?.[key] || "") + value;
          return result;
        }, { ...(base.toolArgsRawMap || {}) })
      : base.toolArgsRawMap;
    const replyParts = batch.replyPartUpdates
      ? applyReplyPartUpdates(batch.replyParts ?? base.replyParts, batch.replyPartUpdates)
      : batch.replyParts ?? base.replyParts;
    const hasStructuredReplyParts = Boolean(batch.replyParts || batch.replyPartUpdates);
    const nextMessage: ChatMessage = {
      ...base,
      content: hasStructuredReplyParts
        ? replyParts?.filter((part) => part.kind === "answer").map((part) => part.text).join("") ?? ""
        : content + batch.delta,
      reasoningContent: hasStructuredReplyParts
        ? replyParts?.filter((part) => part.kind === "reasoning").map((part) => part.text).join("")
        : (base.reasoningContent || "") + batch.reasoningDelta,
      reasoningSummaryParts: hasStructuredReplyParts
        ? replyParts?.filter((part) => part.kind === "summary").map((part) => part.text)
        : base.reasoningSummaryParts,
      replyParts,
      characterName: batch.characterName ?? base.characterName,
      toolName: batch.toolName ?? base.toolName,
      toolArgs: batch.toolArgs ?? base.toolArgs,
      toolArgsRawMap: batch.toolArgs ? undefined : mergedToolArgsRawMap,
      activeToolCallKey: batch.toolArgs ? undefined : (batch.activeToolCallKey ?? base.activeToolCallKey),
    };
    return {
      ...resolved,
      liveRows: resolved.liveRows.map((row) => row.id === batch.streamId
        ? { ...row, version, message: nextMessage, streaming: true, frozen: false }
        : row),
      liveVersion: version,
      currentStreamId: batch.streamId,
      processing: true,
    };
  }),

  queueStreamFinish: (streamId, content, metrics, finishReason) => set((state) => {
    const live = state.liveRows.find((row) => row.id === streamId && row.streaming);
    if (!live || state.pendingStreamFinishes[streamId]) return state;
    return {
      pendingStreamFinishes: {
        ...state.pendingStreamFinishes,
        [streamId]: { streamId, content, metrics, finishReason },
      },
      liveRows: state.liveRows.map((row) => row.id === streamId
        ? { ...row, message: {
            ...row.message, content: content || row.message.content,
            replyParts: finishReason === "error" && content ? undefined : row.message.replyParts,
          } }
        : row),
    };
  }),

  finishStream: (streamId, content, metrics, visibleAtFinish = false, finishReason, options) => {
    set((state) => {
      const queuedFinish = state.pendingStreamFinishes[streamId];
      const effectiveFinishReason = finishReason ?? queuedFinish?.finishReason ?? "stop";
      const pendingStreamFinishes = { ...state.pendingStreamFinishes };
      delete pendingStreamFinishes[streamId];
      const existing = state.liveRows.find((row) => row.id === streamId);
      if (!existing && !state.pendingStreamFinishes[streamId]) return state;
      const version = state.pendingStreamFinishes[streamId]
        ? (existing?.version ?? state.liveVersion) : state.liveVersion + 1;
      const nextLiveRows: LiveChatRow[] = [];
      const rowHeights = { ...state.rowHeights };
      const streamHistoryLinks = { ...state.streamHistoryLinks };
      for (const row of state.liveRows) {
        if (row.id !== streamId) {
          nextLiveRows.push(row);
          continue;
        }
        const message = {
          ...row.message,
          content: content || row.message.content,
          replyParts: effectiveFinishReason === "error" && content ? undefined : row.message.replyParts,
          reasoningDuration: metrics?.reasoning_duration_ms ?? row.message.reasoningDuration,
          contentDuration: metrics?.content_duration_ms ?? row.message.contentDuration,
          completionTokens: metrics?.completion_tokens ?? row.message.completionTokens,
          tokensPerSecond: metrics?.tokens_per_second ?? row.message.tokensPerSecond,
        };
        const completedRow: LiveChatRow = { ...row, message };
        const removeEmptyActivityStream = effectiveFinishReason.length > 0
          && isSemanticallyEmptyActivityRow(completedRow);
        if (options?.discard || removeEmptyActivityStream) {
          delete rowHeights[row.renderId || row.id];
          delete streamHistoryLinks[row.id];
          continue;
        }
        const text = typeof message.content === "string" ? message.content.trim() : "";
        const hasToolParameterStream = Boolean(message.toolName || message.toolArgs || message.toolArgsRawMap);
        const removeInvisibleToolStream = message.role === "assistant"
          && !text
          && !message.reasoningContent?.trim()
          && !message.reasoningSummaryParts?.some((part) => part.trim())
          && !message.isSystemStatus
          && hasToolParameterStream;
        if (removeInvisibleToolStream) {
          delete rowHeights[row.renderId || row.id];
          delete streamHistoryLinks[row.id];
          continue;
        }
        const preserveExpanded = row.streaming && visibleAtFinish
          && message.role === "assistant" && !message.isSystemStatus
          && isLongChatMessage(message) && !row.collapseManuallyChanged;
        nextLiveRows.push({
          ...row, version, streaming: false, frozen: true,
          activityPlaceholder: false,
          provisional: false,
          preserveExpanded: row.preserveExpanded || preserveExpanded,
          message: preserveExpanded ? { ...message, collapsed: false } : message,
        });
      }
      return {
        pendingStreamFinishes,
        liveVersion: state.pendingStreamFinishes[streamId] ? state.liveVersion : version,
        currentStreamId: state.currentStreamId === streamId ? null : state.currentStreamId,
        liveRows: nextLiveRows,
        rowHeights,
        streamHistoryLinks,
      };
    });
  },

  clearLive: () => set((state) => {
    const rowHeights = { ...state.rowHeights };
    for (const row of state.liveRows) delete rowHeights[row.renderId || row.id];
    return {
      liveRows: [], currentStreamId: null, liveVersion: 0, rowHeights,
      pendingStreamFinishes: {}, streamHistoryLinks: {},
      mainSessionActivity: null, processing: false,
    };
  }),
  setProcessing: (processing) => set({ processing }),
  setRequireToolCall: (requireToolCall) => set({ requireToolCall }),
  clearRequireToolCall: (sessionId) => {
    if (get().sessionId === sessionId) set({ requireToolCall: false });
  },
  setDraft: (draftHtml, draftText) => set({ draftHtml, draftText }),

  addPendingMessage: (clientMessageId, content, targetSessions) => set((state) => ({
    pendingMessages: {
      ...state.pendingMessages,
      [clientMessageId]: {
        content, timestamp: Date.now(), sentAt: null, sessionId: state.sessionId,
        contentPreview: previewInputMaterial(content), materialTruncated: false,
        materialCharacters: countInputMaterialCharacters(content),
        targetSessions: [...targetSessions],
        targetOutcomes: Object.fromEntries(targetSessions.map((target) => [target, { status: "pending" as const, reason: null }])),
        mainConsumption: targetSessions.includes(MAIN_INPUT_TARGET) ? "waiting" : "not_applicable",
        noticeDismissed: false,
      },
    },
  })),

  markPendingMessageSent: (id) => set((state) => {
    const item = state.pendingMessages[id];
    if (!item) return state;
    return { pendingMessages: { ...state.pendingMessages, [id]: { ...item, sentAt: Date.now() } } };
  }),
  applyUserMessageDelivery: (event) => {
    let allRejected = false;
    set((state) => {
      const item = state.pendingMessages[event.client_message_id];
      if (state.sessionId !== event.session_id || !item || item.sessionId !== event.session_id) return state;
      if (event.targets.length !== item.targetSessions.length
        || event.targets.some((target) => !item.targetSessions.includes(target.target_session_id))) {
        console.error("Delivery receipt target set does not match the request");
        return state;
      }
      if (event.targets.some((target) => {
        const previous = item.targetOutcomes[target.target_session_id];
        return (previous.status === "accepted" || previous.status === "rejected") && previous.status !== target.status;
      })) {
        console.error("Conflicting delivery receipt ignored");
        return state;
      }
      const targetOutcomes = { ...item.targetOutcomes };
      for (const target of event.targets) {
        const previous = targetOutcomes[target.target_session_id];
        if (previous.status === "pending" || previous.status === "unknown") {
          targetOutcomes[target.target_session_id] = { status: target.status, reason: target.reason ?? null };
        }
      }
      allRejected = item.targetSessions.every((target) => targetOutcomes[target].status === "rejected");
      const next: PendingChatMessage = { ...item, targetOutcomes,
        mainConsumption: targetOutcomes[MAIN_INPUT_TARGET]?.status === "rejected" ? "not_applicable" : item.mainConsumption };
      return { pendingMessages: settlePendingMessages({ ...state.pendingMessages, [event.client_message_id]: next }) };
    });
    if (allRejected) get().cancelOptimisticMainSessionActivity(`local:${event.client_message_id}`);
  },
  removePendingMessages: (ids) => set((state) => {
    const pendingMessages = { ...state.pendingMessages };
    for (const id of ids) {
      const item = pendingMessages[id];
      if (!item || !item.targetSessions.includes(MAIN_INPUT_TARGET)) continue;
      if (item.targetOutcomes[MAIN_INPUT_TARGET].status === "rejected") console.error("Main consumption contradicts rejection receipt");
      pendingMessages[id] = { ...item, mainConsumption: "confirmed", targetOutcomes: {
        ...item.targetOutcomes, [MAIN_INPUT_TARGET]: { status: "accepted", reason: null },
      } };
    }
    return { pendingMessages: settlePendingMessages(pendingMessages) };
  }),
  discardPendingMessages: (ids) => set((state) => {
    if (!ids.length) return state;
    const pendingMessages = { ...state.pendingMessages };
    for (const id of ids) delete pendingMessages[id];
    return { pendingMessages };
  }),
  expirePendingDeliveries: (now) => set((state) => {
    const pendingMessages = { ...state.pendingMessages };
    for (const [id, item] of Object.entries(pendingMessages)) {
      if (item.sentAt === null || now - item.sentAt < INPUT_DELIVERY_TIMEOUT_MS) continue;
      const targetOutcomes = Object.fromEntries(item.targetSessions.map((target) => [target,
        item.targetOutcomes[target].status === "pending"
          ? { status: "unknown" as const, reason: null } : item.targetOutcomes[target],
      ]));
      pendingMessages[id] = { ...item, targetOutcomes,
        mainConsumption: targetOutcomes[MAIN_INPUT_TARGET]?.status === "unknown" && item.mainConsumption === "waiting"
          ? "unknown" : item.mainConsumption };
    }
    return { pendingMessages: settlePendingMessages(pendingMessages) };
  }),
  markPendingDeliveriesUnknown: () => set((state) => {
    const pendingMessages = Object.fromEntries(Object.entries(state.pendingMessages).map(([id, item]) => [id, {
      ...item,
      targetOutcomes: Object.fromEntries(item.targetSessions.map((target) => [target,
        item.targetOutcomes[target].status === "pending" ? { status: "unknown" as const, reason: null } : item.targetOutcomes[target],
      ])),
      mainConsumption: item.mainConsumption === "waiting" ? "unknown" as const : item.mainConsumption,
    }]));
    return { pendingMessages: settlePendingMessages(pendingMessages) };
  }),
  dismissPendingDelivery: (id) => set((state) => {
    const item = state.pendingMessages[id];
    if (!item) return state;
    return { pendingMessages: settlePendingMessages({ ...state.pendingMessages, [id]: { ...item, noticeDismissed: true } }) };
  }),
  clearPendingMessages: () => set({ pendingMessages: {} }),
  setFollowMode: (followMode) => set({ followMode }),
  setVisibleRange: (visibleRange) => set({ visibleRange }),
  setScrollMetrics: (scrollMetrics) => set((state) => {
    const previous = state.scrollMetrics;
    if (
      Math.abs(previous.scrollTop - scrollMetrics.scrollTop) < CHAT_MEASUREMENT_EPSILON_PX
      && Math.abs(previous.scrollHeight - scrollMetrics.scrollHeight) < CHAT_MEASUREMENT_EPSILON_PX
      && Math.abs(previous.viewportHeight - scrollMetrics.viewportHeight) < CHAT_MEASUREMENT_EPSILON_PX
    ) return state;
    return { scrollMetrics };
  }),
  mergeRowHeights: (entries) => set((state) => {
    let changed = false;
    const rowHeights = { ...state.rowHeights };
    for (const entry of entries) {
      if (!entry.id || !Number.isFinite(entry.height) || entry.height <= 0) continue;
      if (Math.abs((rowHeights[entry.id] ?? 0) - entry.height) < CHAT_MEASUREMENT_EPSILON_PX) continue;
      rowHeights[entry.id] = entry.height;
      changed = true;
    }
    return changed ? { rowHeights } : state;
  }),
  removeRowHeights: (ids) => set((state) => {
    let changed = false;
    const rowHeights = { ...state.rowHeights };
    for (const id of ids) {
      if (id in rowHeights) {
        delete rowHeights[id];
        changed = true;
      }
    }
    return changed ? { rowHeights } : state;
  }),
  setAtBottom: (atBottom) => set({ atBottom }),
  beginUserHeightMutation: () => set({ userHeightMutation: true }),
  finishUserHeightMutation: (atBottom) => set({
    userHeightMutation: false,
    atBottom,
    followMode: atBottom ? "following" : "detached",
  }),
  setResourcesLoading: (resourcesLoading) => set({ resourcesLoading }),
  setResources: (resources) => set({ resources, resourcesError: null }),
  setResourcesError: (resourcesError) => set({ resourcesError }),
}));
