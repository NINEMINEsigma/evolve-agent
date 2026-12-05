import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from "react";
import type {
  ApprovalMode,
  AskAnswerItem,
  AskRequest,
  ClientDiagnostic,
  ContentBlock,
  ConfirmRequest,
  CronTask,
  DynamicEndpoint,
  HistoryRowLink,
  InterruptResponse,
  MessageContent,
  NonStreamWSMessage,
  OperationNotice,
  ShellInfo,
  SubagentSession,
  TaskProgress,
  WSMessage,
} from "../types";
import type { SessionToolResourcesDto, SessionResourceScope } from "../types/sessionResources";
import { HttpResponseError } from "../services/httpErrors";
import errorLabels from "../services/httpErrorLabels.json";
import { collectClientInfo } from "../constants/clientInfo";
import { COLLOQUY_SID } from "../constants/session";
import { STORAGE_KEYS } from "../constants/storage";
import { TIMING } from "../constants/timing";
import { WS_CONNECTION_WELCOME_TEXT, WS_IN, WS_OUT } from "../constants/ws";
import { extractContentBlocks, generateUUID, parseToolResult } from "../utils";
import { chatRuntimeController } from "../features/chat/chatRuntimeController";
import { useChatRuntimeStore } from "../features/chat/chatRuntimeStore";
import { isRegenerateTrimPayload } from "../features/chat/regenerateTrim";
import {
  isMainSessionBusyForToolCall,
  shouldRequireToolCall,
  TOOL_CALL_REQUIREMENT_LABELS,
} from "../features/chat/toolCallRequirement";
import { hasMountedChatList } from "../features/chat/chatViewport";
import { createStreamFrameBuffer, type StreamFrameBuffer } from "../features/chat/streamFrameBuffer";
import { useLlmProfiles } from "./useLlmProfiles";
import { useSessionStore, type SessionStore } from "./useSessionStore";
import { publishChatAgentspaceEvent } from "../services/chatAgentspaceEventBus";
import { fetchJsonWithTimeout } from "../services/fetchJsonWithTimeout";
import { clientDiagnosticFrame, routeChatTransportMessage } from "./chatTransportRouting";
import { decodeShellInfo } from "../services/shellResourcesApi";
import { useMainSessionActivityPolling } from "../features/chat/useMainSessionActivityPolling";
import { useSubagentManager } from "./useSubagentManager";
import { useUploadManager, type UploadManager } from "./useUploadManager";
import { useWebSocketConnection } from "./useWebSocketConnection";
import { useCharacterAvatarStore } from "../features/characterAvatars/characterAvatarStore";
import { isMainAgentIdentity } from "../features/characterAvatars/mainAgentIdentity";
import { getVisibleAgentUsage, isTokenUsageRecord } from "../features/usage/usageSnapshot";
import type { InputTargetEnvironment, InputTargetScope } from "../features/inputTargets/types";
import { sameTargetScope, subagentInputBlock } from "../features/inputTargets/inputTargetSelection";
import inputTargetLabels from "../features/inputTargets/inputTargetMessages.json";
import { useInputTargetSelection } from "../features/inputTargets/useInputTargetSelection";
import { INPUT_DELIVERY_TIMEOUT_MS, INPUT_DELIVERY_PREVIEW_LIMIT, MAIN_INPUT_TARGET } from "../constants/inputTargets";

export type { PendingImage, PendingAudio, PendingVideo } from "./useUploadManager";
export type WebSocketState = ReturnType<typeof useWebSocket>;

const CRITICAL_TIMEOUT_MS = TIMING.CRITICAL_REQUEST_TIMEOUT;

function isApprovalMode(value: unknown): value is ApprovalMode {
  return value === "manual" || value === "handsfree" || value === "yolo";
}

function objectValue(payload: unknown): Record<string, unknown> {
  if (payload === null || typeof payload !== "object" || Array.isArray(payload)) {
    throw new Error("Expected a JSON object");
  }
  return payload as Record<string, unknown>;
}

function requestOperation(path: string, init: RequestInit): Promise<Record<string, unknown>> {
  return fetchJsonWithTimeout(path, init, { timeoutMs: CRITICAL_TIMEOUT_MS, phase: "chat-operation" }, objectValue);
}
function decodeInterrupt(value: unknown, sid: string): InterruptResponse {
  const data = objectValue(value);
  if (data.session_id !== sid || typeof data.interrupted !== "boolean"
    || !["idle", "cancelled", "timeout", "failed"].includes(String(data.status))
    || (data.reason !== undefined && data.reason !== null && typeof data.reason !== "string")
    || (data.error !== undefined && data.error !== null && typeof data.error !== "string")) {
    throw new Error(errorLabels.invalidResponse);
  }
  return data as unknown as InterruptResponse;
}

/** Shell 列表：列表必须存在且为数组；逐项核对归属、running 与身份字段类型。 */
function decodeSessionShells(payload: unknown, sessionId: string): ShellInfo[] {
  const value = objectValue(payload);
  const raw = value.shells;
  if (!Array.isArray(raw)) throw new Error("Shells payload is not an array");
  return raw.map((entry) => decodeShellInfo(entry, sessionId));
}

/** Cron 列表：列表必须存在且为数组；should_schedule 为 boolean、next_run 为 string|null。 */
function decodeSessionCronTasks(payload: unknown): CronTask[] {
  const value = objectValue(payload);
  const raw = value.tasks;
  if (!Array.isArray(raw)) throw new Error("Cron tasks payload is not an array");
  return raw.map((entry) => {
    const item = objectValue(entry);
    if (typeof item.task_id !== "string" || typeof item.should_schedule !== "boolean") {
      throw new Error("Invalid cron task entry");
    }
    if (item.next_run !== null && typeof item.next_run !== "string") {
      throw new Error("Invalid cron next_run");
    }
    if (item.is_wait !== undefined && typeof item.is_wait !== "boolean") {
      throw new Error("Invalid cron wait flag");
    }
    if (item.wait_message !== undefined && typeof item.wait_message !== "string") {
      throw new Error("Invalid cron wait message");
    }
    return entry as CronTask;
  });
}

/** 工具资源：顶层 session_id 必须等于请求 Scope，容器类型逐项校验。 */
function decodeSessionToolResources(payload: unknown, sessionId: string): SessionToolResourcesDto {
  const value = objectValue(payload);
  if (value.session_id !== sessionId) throw new Error("Tool resources belong to a different session");
  const taskProgress = objectValue(value.task_progress);
  const rawEndpoints = value.dynamic_endpoints;
  if (!Array.isArray(rawEndpoints)) throw new Error("Invalid dynamic endpoints payload");
  const dynamicEndpoints = rawEndpoints.map((entry) => {
    const item = objectValue(entry);
    if (typeof item.name !== "string" || typeof item.url !== "string"
      || typeof item.agent_name !== "string" || typeof item.created_at !== "number"
      || !Number.isFinite(item.created_at)) {
      throw new Error("Invalid dynamic endpoint entry");
    }
    return entry as DynamicEndpoint;
  });
  return {
    session_id: sessionId,
    task_progress: taskProgress as Record<string, TaskProgress>,
    dynamic_endpoints: dynamicEndpoints,
  };
}

/** 子会话快照：外层 session_id 与请求 Scope 一致，subagents 为非数组对象。 */
function decodeSessionSubagents(payload: unknown, sessionId: string): Record<string, SubagentSession> {
  const value = objectValue(payload);
  if (value.session_id !== sessionId) throw new Error("Subagents belong to a different session");
  const subagents = value.subagents;
  if (subagents === null || typeof subagents !== "object" || Array.isArray(subagents)) {
    throw new Error("Invalid subagents payload");
  }
  for (const [id, entry] of Object.entries(subagents as Record<string, unknown>)) {
    const item = objectValue(entry);
    if (typeof item.session_id !== "string" || item.session_id !== id || typeof item.name !== "string") {
      throw new Error("Invalid subagent entry");
    }
    if (item.status !== "running" && item.status !== "completed" && item.status !== "terminated") {
      throw new Error("Invalid subagent status");
    }
    if (!Array.isArray(item.feedback) || !Array.isArray(item.pending_approvals)) {
      throw new Error("Invalid subagent lists");
    }
    if (item.interactive !== undefined && typeof item.interactive !== "boolean") {
      throw new Error("Invalid subagent interactive flag");
    }
  }
  return subagents as Record<string, SubagentSession>;
}

export function useWebSocket() {
  const conn = useWebSocketConnection();
  const subagent = useSubagentManager();
  const processing = useChatRuntimeStore((state) => state.processing);
  const pendingDeliveries = useChatRuntimeStore((state) => state.pendingMessages);
  const sessionRef = useRef<SessionStore | null>(null);
  const uploadRef = useRef<UploadManager | null>(null);
  const connRef = useRef(conn);
  const subagentRef = useRef(subagent);
  const regenerateRequestSequenceRef = useRef(0);
  const regenerateRequestRef = useRef<{
    sequence: number;
    sessionId: string;
    socket: WebSocket;
    messageIndex: number;
    optimisticActivityId: string | null;
    trimConfirmed: boolean;
  } | null>(null);
  const connectionSessionRef = useRef<string | null>(null);
  // 只用于阻止切会话期间提交旧身份；不承载新的会话真相源。
  const sessionTransitionRef = useRef(true);
  const targetScopeRef = useRef<InputTargetScope>({ sessionId: "", epoch: 0 });
  const advanceTargetScope = useCallback((sessionId: string) => {
    const scope = { sessionId, epoch: targetScopeRef.current.epoch + 1 };
    targetScopeRef.current = scope;
    sessionRef.current?.beginAgentRosterScope(scope);
    sessionRef.current?.dynamicEndpointResource.reset();
    subagentRef.current.beginTargetScope(scope);
    return scope;
  }, []);
  const targetRefreshRef = useRef<{ scope: InputTargetScope; promise: Promise<void> } | null>(null);
  const refreshInputTargets = useCallback((): Promise<void> => {
    const scope = targetScopeRef.current;
    const owner = sessionRef.current;
    if (!scope.sessionId || !owner || owner.resourceScope.sessionId !== scope.sessionId
      || connRef.current.wsRef.current?.readyState !== WebSocket.OPEN) return Promise.resolve();
    const existing = targetRefreshRef.current;
    if (existing && sameTargetScope(scope, existing.scope)) return existing.promise;
    const resourceScope = owner.resourceScope;
    const request = { scope, promise: Promise.resolve() };
    const run = async () => {
      for (let attempt = 0; attempt < 2; attempt += 1) {
        if (!sameTargetScope(scope, targetScopeRef.current) || !owner.isResourceScopeCurrent(resourceScope)) return;
        const token = subagentRef.current.beginSnapshot(scope);
        try {
          const subagents = await fetchJsonWithTimeout(
            `/api/sessions/${scope.sessionId}/subagents`, {},
            { timeoutMs: CRITICAL_TIMEOUT_MS, phase: "subagents" },
            (payload) => decodeSessionSubagents(payload, scope.sessionId),
          );
          if (!sameTargetScope(scope, targetScopeRef.current) || !owner.isResourceScopeCurrent(resourceScope)) return;
          if (subagentRef.current.mergeSnapshot(token, { subagents })) return;
          if (attempt === 1) subagentRef.current.failSnapshot(token, inputTargetLabels.snapshotChanging);
        } catch (error) {
          if (sameTargetScope(scope, targetScopeRef.current) && owner.isResourceScopeCurrent(resourceScope)) {
            subagentRef.current.failSnapshot(token, error instanceof Error ? error.message : inputTargetLabels.snapshotError);
          }
          return;
        }
      }
    };
    request.promise = run().finally(() => {
      if (targetRefreshRef.current === request) targetRefreshRef.current = null;
    });
    targetRefreshRef.current = request;
    return request.promise;
  }, []);

  const isResourceScopeCurrent = useCallback((scope: SessionResourceScope): boolean =>
    sessionRef.current?.isResourceScopeCurrent(scope) ?? false, []);
  const showOperationNoticeForScope = useCallback((scope: SessionResourceScope, notice: OperationNotice): void => {
    const owner = sessionRef.current;
    if (owner?.isResourceScopeCurrent(scope)) owner.showOperationNotice(notice);
  }, []);

  const fetchToolResourcesRef = useRef(async (sid: string) => {
    if (!sid) return;
    const owner = sessionRef.current;
    if (!owner || owner.sessionId !== sid) return;
    // 端点快照使用自己的 Token（同一 sid 同源在途读取合并）；子会话读取独立进行。
    const endpointToken = owner.dynamicEndpointResource.beginRequest();
    const scope = { sessionId: sid, generation: owner.resourceScope.generation };
    const connectionScope = targetScopeRef.current;
    const [toolRes] = await Promise.allSettled([
      endpointToken
        ? fetchJsonWithTimeout(
            `/api/sessions/${sid}/tool-resources`, { signal: endpointToken.signal },
            { timeoutMs: CRITICAL_TIMEOUT_MS, phase: "tool-resources" },
            (payload) => decodeSessionToolResources(payload, sid),
          )
        : Promise.reject(new Error("Tool resources read skipped")),
      refreshInputTargets(),
    ]);
    if (!owner.isResourceScopeCurrent(scope) || !sameTargetScope(connectionScope, targetScopeRef.current)) return;
    if (endpointToken) {
      if (toolRes.status === "fulfilled") {
        owner.setTaskProgress(toolRes.value.task_progress);
        owner.dynamicEndpointResource.completeRequest(endpointToken, toolRes.value.dynamic_endpoints);
      } else {
        owner.dynamicEndpointResource.failRequest(endpointToken, toolRes.reason instanceof Error ? toolRes.reason.message : errorLabels.requestFailed);
      }
    }
  });

  const session = useSessionStore({
    onSessionRotated: (newSid) => {
      const connection = connRef.current;
      const socket = connection.wsRef.current;
      const oldSid = connectionSessionRef.current;
      if (!socket || !oldSid) return;
      frameBufferRef.current?.cancel();
      connectionSessionRef.current = newSid;
      connection.setResumeSessionId(socket, newSid);
      window.history.replaceState({}, "", `/?session=${encodeURIComponent(newSid)}`);
      sessionTransitionRef.current = true;
      advanceTargetScope(newSid);
      subagentRef.current.setSubagentSessionsMap((previous) => ({ ...previous, [oldSid]: {} }));
      chatRuntimeController.beginSession(newSid);
      void chatRuntimeController.initialize(newSid);
    },
  });

  useEffect(() => {
    if (!conn.connected) return;
    const scope = targetScopeRef.current;
    let due = Infinity;
    for (const item of Object.values(pendingDeliveries)) {
      if (item.sessionId === scope.sessionId && item.sentAt !== null
        && item.targetSessions.some((id) => item.targetOutcomes[id].status === "pending")) {
        due = Math.min(due, item.sentAt + INPUT_DELIVERY_TIMEOUT_MS);
      }
    }
    if (!Number.isFinite(due)) return;
    const timer = setTimeout(() => {
      if (sameTargetScope(scope, targetScopeRef.current)
        && useChatRuntimeStore.getState().sessionId === scope.sessionId) {
        const state = useChatRuntimeStore.getState();
        const now = Date.now();
        const newlyUnknown = Object.values(state.pendingMessages).some((item) => item.sentAt !== null
          && now - item.sentAt >= INPUT_DELIVERY_TIMEOUT_MS
          && item.targetSessions.some((id) => item.targetOutcomes[id].status === "pending"));
        state.expirePendingDeliveries(now);
        if (newlyUnknown) sessionRef.current?.showOperationNotice({ kind: "warning", message: inputTargetLabels.unknown });
      }
    }, Math.max(0, due - Date.now()));
    return () => clearTimeout(timer);
  }, [pendingDeliveries, conn.connected, session.sessionId, session.agentRoster.scope.epoch]);

  const appendLocalMessage = useCallback((
    role: "user" | "assistant" | "system" | "error" | "tool",
    content: MessageContent,
  ) => {
    useChatRuntimeStore.getState().appendLiveMessage({ role, content, id: generateUUID() });
  }, []);

  const upload = useUploadManager({
    wsRef: conn.wsRef,
    sessions: session.sessions,
    sessionId: session.sessionId,
    addMessage: (role, content) => appendLocalMessage(role, content),
  });
  const llmProfiles = useLlmProfiles(session.sessionId);
  const llmProfilesRef = useRef(llmProfiles);
  const identitySessionId = useCharacterAvatarStore((state) => state.sessionId);
  const mainIdentity = useCharacterAvatarStore((state) => state.identity);
  const isMultiAgent = session.agentRoster.scope.sessionId === session.sessionId
    && session.agentRoster.status === "ready" && session.agentRoster.names.length > 0;
  const primaryAgentName = session.agentRoster.scope.sessionId === session.sessionId
    && session.agentRoster.status === "ready" && identitySessionId === session.sessionId && mainIdentity
    && (!session.agentRoster.names.length || session.agentRoster.names.includes(mainIdentity.character_name))
    ? mainIdentity.character_name : null;
  const agentUsage = useMemo(() => {
    const roster = session.agentRoster;
    if (roster.scope.sessionId !== session.sessionId || roster.status !== "ready") return [];
    const names = roster.names.length > 0 ? roster.names
      : identitySessionId === session.sessionId && mainIdentity ? [mainIdentity.character_name] : [];
    return getVisibleAgentUsage(session.usage, names);
  }, [session.agentRoster, session.sessionId, session.usage, identitySessionId, mainIdentity]);
  const readInputEnvironment = useCallback((): InputTargetEnvironment => {
    const scope = targetScopeRef.current;
    const identity = useCharacterAvatarStore.getState();
    const owner = sessionRef.current;
    return {
      scope,
      roster: owner?.readAgentRoster() ?? { scope, status: "loading", names: [], error: null },
      mainIdentity: identity.identity,
      identitySessionId: identity.sessionId,
    };
  }, []);
  const inputTargets = useInputTargetSelection({
    sessionId: session.sessionId,
    environment: { scope: targetScopeRef.current, roster: session.agentRoster, mainIdentity, identitySessionId },
    readEnvironment: readInputEnvironment,
    onNotice: session.showOperationNotice,
  });
  const inputTargetsRef = useRef(inputTargets);
  useLayoutEffect(() => { inputTargetsRef.current = inputTargets; }, [inputTargets]);
  useMainSessionActivityPolling(session.sessionId, conn.connected);

  const frameBufferRef = useRef<StreamFrameBuffer | null>(null);
  if (frameBufferRef.current === null) {
    frameBufferRef.current = createStreamFrameBuffer((batch) => {
      useChatRuntimeStore.getState().applyStreamBatch(batch);
    });
  }

  useEffect(() => { connRef.current = conn; }, [conn]);
  useLayoutEffect(() => { sessionRef.current = session; }, [session]);
  useEffect(() => { uploadRef.current = upload; }, [upload]);
  useEffect(() => { subagentRef.current = subagent; }, [subagent]);
  useEffect(() => { llmProfilesRef.current = llmProfiles; }, [llmProfiles]);
  useEffect(() => {
    const sid = session.sessionId;
    sessionTransitionRef.current = !sid || sid !== useChatRuntimeStore.getState().sessionId;
  });

  const reportTransportDiagnostic = useCallback((diagnostic: ClientDiagnostic) => {
    const sid = sessionRef.current?.sessionId || "";
    const now = Date.now();
    const socket = connRef.current?.wsRef.current;
    const state = socket?.readyState === WebSocket.OPEN ? "OPEN"
      : socket?.readyState === WebSocket.CONNECTING ? "CONNECTING"
        : socket?.readyState === WebSocket.CLOSING ? "CLOSING"
          : socket ? "CLOSED" : diagnostic.websocket_state;
    const payload: ClientDiagnostic = {
      kind: diagnostic.kind,
      phase: diagnostic.phase,
      duration_ms: diagnostic.duration_ms,
      websocket_state: state,
      last_recv_age_ms: Math.max(0, now - (connRef.current?.lastRecvAtRef.current ?? now)),
      last_pong_age_ms: Math.max(0, now - (connRef.current?.lastPongAtRef.current ?? now)),
    };
    sessionRef.current?.showOperationNotice({
      kind: "error",
      message: `会话 ${sid || "未连接"} 的${payload.phase}请求等待 ${(payload.duration_ms / 1000).toFixed(1)} 秒后超时，请重试。`,
    });
    if (socket?.readyState === WebSocket.OPEN) {
      connRef.current.send(clientDiagnosticFrame(sid, payload));
    }
  }, []);

  useEffect(() => {
    chatRuntimeController.setDiagnosticReporter(reportTransportDiagnostic);
    return () => chatRuntimeController.setDiagnosticReporter(null);
  }, [reportTransportDiagnostic]);

  const receiveUsageSnapshot = useCallback((sid: string, value: unknown): void => {
    if (!isTokenUsageRecord(value)) {
      console.error("Invalid usage snapshot");
      return;
    }
    sessionRef.current?.applyUsageSnapshot(sid, value);
  }, []);

  const acceptSession = useCallback((sid: string): void => {
    const connection = connRef.current;
    const socket = connection.wsRef.current;
    if (!socket || !sid) return;
    const runtime = useChatRuntimeStore.getState();
    connectionSessionRef.current = sid;
    connection.setResumeSessionId(socket, sid);
    if (sessionRef.current?.sessionId !== sid) {
      sessionTransitionRef.current = true;
      sessionRef.current?.setSessionId(sid);
    }
    localStorage.setItem(STORAGE_KEYS.SESSION_ID, sid);
    advanceTargetScope(sid);
    if (runtime.sessionId !== sid) {
      chatRuntimeController.beginSession(sid);
      void chatRuntimeController.initialize(sid);
    } else {
      void chatRuntimeController.reloadHistory(sid, runtime.liveVersion);
    }
  }, [advanceTargetScope]);

  const handleHistorySync = useCallback((message: NonStreamWSMessage) => {
    const sid = connectionSessionRef.current;
    if (!sid) return;
    receiveUsageSnapshot(sid, message.usage);
    const targetScope = targetScopeRef.current.sessionId === sid
      ? targetScopeRef.current : advanceTargetScope(sid);
    if (Array.isArray(message.agents)) sessionRef.current?.applyAgentRoster(targetScope, message.agents);
    else if (message.agents === null) sessionRef.current?.applyAgentRoster(targetScope, []);
    if (typeof message.processing === "boolean") useChatRuntimeStore.getState().setProcessing(message.processing);
    const historyCount = message.history_count;
    void chatRuntimeController.syncCanonicalHistory(
      typeof historyCount === "number" && Number.isSafeInteger(historyCount) && historyCount >= 0 ? historyCount : null,
    );
    fetchToolResourcesRef.current(sid);
    sessionRef.current?.fetchSessions();
  }, [advanceTargetScope, receiveUsageSnapshot]);

  const handleNonStreamMessage = useCallback((message: NonStreamWSMessage) => {
    if (routeChatTransportMessage(
      message,
      sessionRef.current?.sessionId || "",
      publishChatAgentspaceEvent,
    )) return;
    if (message.type === WS_IN.LLM_PROFILE_CHANGED) {
      llmProfilesRef.current.handleProfileChanged(message);
      return;
    }
    if (message.type === WS_IN.APPROVAL_PROFILE_CHANGED) {
      llmProfilesRef.current.handleApprovalProfileChanged(message);
      return;
    }
    if (message.type === WS_IN.METADATA_PROFILE_CHANGED) {
      llmProfilesRef.current.handleMetadataProfileChanged(message);
      return;
    }
    if (message.type === WS_IN.TOOLCHAIN_SUMMARY_PROFILE_CHANGED) {
      llmProfilesRef.current.handleToolchainSummaryProfileChanged(message);
      return;
    }
    if (message.type === WS_IN.MODALITY_PROFILE_CHANGED) {
      llmProfilesRef.current.handleModalityProfileChanged(message);
      return;
    }
    if (message.type === WS_IN.HANDSFREE_MODE) {
      const mode = isApprovalMode(message.approval_mode)
        ? message.approval_mode
        : typeof message.handsfree_mode === "boolean"
          ? message.handsfree_mode ? "handsfree" : "manual"
          : null;
      if (mode) {
        sessionRef.current?.setApprovalMode(mode);
        sessionRef.current?.setApprovalModeSyncStatus("ready");
      }
      return;
    }
    if (message.type === WS_IN.HISTORY_SYNC) {
      frameBufferRef.current?.flush();
      handleHistorySync(message);
      return;
    }
    if (message.type === WS_IN.USER_MESSAGE) {
      const clientId = message.client_message_id;
      const liveId = clientId || generateUUID();
      const rowId = Number.isSafeInteger(message.index) && (message.index ?? -1) >= 0
        ? `history:${message.index}:message` : undefined;
      useChatRuntimeStore.getState().appendLiveMessage({
        role: "user",
        content: message.content ?? "",
        id: liveId,
        clientMessageId: clientId,
        characterName: message.character_name,
        messageIndex: message.index,
        visibleCharacters: message.visible_characters,
        responseCharacters: message.response_characters,
        messageSuffix: message.message_suffix,
        dynamicMessageSuffix: message.dynamic_message_suffix,
      }, false, rowId);
      if (!rowId) console.error("User message is missing a valid history index");
      if (clientId) useChatRuntimeStore.getState().removePendingMessages([clientId]);
      useChatRuntimeStore.getState().placeProvisionalActivityAfterUser();
      return;
    }
    if (message.type === WS_IN.TOOL_CALLS_DISCARDED) {
      frameBufferRef.current?.flush();
      // session_id / stream_id / tool_call_ids 已由解码层严格校验；
      // Store 只接受当前会话的权威丢弃事件，按 tool_call_id 删除实时卡片及映射/高度。
      if (message.tool_call_ids?.length && message.session_id) {
        useChatRuntimeStore.getState().discardLiveToolCalls(
          message.tool_call_ids, message.session_id,
        );
      }
      return;
    }
    if (message.type === WS_IN.TOOL_CALL) {
      frameBufferRef.current?.flush();
      if (!message.tool_call_id) {
        const liveId = generateUUID();
        console.error("TOOL_CALL缺少tool_call_id", { liveId });
        useChatRuntimeStore.getState().appendLiveMessage({
          role: "tool",
          content: `${message.character_name ? `${message.character_name} ` : ""}⚡ ${message.tool || "tool"}`,
          id: liveId,
          toolName: message.tool,
          toolArgs: message.args,
          characterName: message.character_name,
        });
        return;
      }
      useChatRuntimeStore.getState().upsertLiveToolCall(
        message.tool_call_id,
        message.tool,
        message.args,
        message.character_name,
      );
      return;
    }
    if (message.type === WS_IN.TOOL_RESULT) {
      frameBufferRef.current?.flush();
      if (typeof message.is_error !== "boolean") {
        throw new Error("tool_result requires a boolean is_error");
      }
      const parsed = parseToolResult(message.result ?? "", message.tool, message.is_error);
      if (!message.tool_call_id) {
        const liveId = generateUUID();
        console.error("TOOL_RESULT缺少tool_call_id", { liveId });
        useChatRuntimeStore.getState().appendLiveMessage({
          role: "tool",
          content: parsed.content ?? message.result ?? "",
          id: liveId,
          toolName: message.tool,
          characterName: message.character_name,
          imageMarkdown: parsed.imageMarkdown,
          downloadInfo: parsed.downloadInfo,
          toolCallMeta: message.tool_call_meta,
          embeddedMessages: message.embedded_messages,
          isError: parsed.isError,
        });
      } else {
        useChatRuntimeStore.getState().completeLiveToolCall(
          message.tool_call_id,
          message.tool,
          {
            content: parsed.content ?? message.result ?? "",
            imageMarkdown: parsed.imageMarkdown,
            downloadInfo: parsed.downloadInfo,
            toolCallMeta: message.tool_call_meta,
            embeddedMessages: message.embedded_messages,
            isError: parsed.isError,
          },
          message.character_name,
        );
      }
      if (message.consumed_client_message_ids?.length) {
        useChatRuntimeStore.getState().removePendingMessages(message.consumed_client_message_ids);
      }
      return;
    }
    if (message.type === WS_IN.ASSISTANT_MESSAGE) {
      const sid = connectionSessionRef.current;
      if (sid) void chatRuntimeController.refreshCommittedTail(sid);
      return;
    }
    if (message.type === WS_IN.ERROR) {
      appendLocalMessage("error", message.message || "未知错误");
      return;
    }
    if (message.type === WS_IN.SYSTEM && typeof message.content === "string") {
      let parsed: Record<string, any> | null = null;
      let isProtocolMeta = false;
      try {
        parsed = objectValue(JSON.parse(message.content));
      } catch {
        // 普通文本 system 消息继续进入聊天区；协议处理错误不在解析边界吞掉。
      }
      if (parsed && "main_agent_identity" in parsed) {
        const sid = message.session_id;
        if (!sid || connectionSessionRef.current !== sid || !isMainAgentIdentity(parsed.main_agent_identity)) return;
        useCharacterAvatarStore.getState().setIdentity(sid, parsed.main_agent_identity);
        isProtocolMeta = true;
      }
      if (parsed && "usage" in parsed && parsed.regenerate_trim !== true) {
        receiveUsageSnapshot(message.session_id ?? "", parsed.usage);
        isProtocolMeta = true;
      }
      if (parsed?.regenerate_trim === true) {
        const sid = message.session_id;
        const trimUsage = parsed.usage;
        if (!sid || connectionSessionRef.current !== sid
          || useChatRuntimeStore.getState().sessionId !== sid) return;
        if (!isRegenerateTrimPayload(parsed)) {
          console.error("Invalid regenerate trim payload");
          sessionRef.current?.showOperationNotice({
            kind: "error",
            message: "\u91cd\u65b0\u751f\u6210\u7684\u5386\u53f2\u622a\u65ad\u901a\u77e5\u65e0\u6548\uff0c\u8bf7\u5237\u65b0\u9875\u9762\u540c\u6b65\u5386\u53f2\u3002",
          });
          return;
        }
        const request = regenerateRequestRef.current;
        if (request && regenerateRequestRef.current === request
          && request.sequence === regenerateRequestSequenceRef.current
          && request.sessionId === sid && request.socket === connRef.current.wsRef.current
          && request.messageIndex === parsed.message_index) {
          request.trimConfirmed = true;
        }
        // 通知后的新流尚未入队；取消旧帧，不能把旧正文刷新到新历史代际。
        frameBufferRef.current?.cancel();
        chatRuntimeController.applyRegenerateTrim(sid, parsed);
        receiveUsageSnapshot(sid, trimUsage);
        return;
      }
      const streamMeta = parsed?.stream_meta;
      if (streamMeta && typeof streamMeta === "object") {
        isProtocolMeta = true;
        const links: HistoryRowLink[] = [];
        if (typeof streamMeta.stream_id === "string" && streamMeta.stream_id.trim()
          && Number.isSafeInteger(streamMeta.history_index) && streamMeta.history_index >= 0) {
          links.push({
            live_id: streamMeta.stream_id, history_row_id: `history:${streamMeta.history_index}:message`,
          });
        }
        if (Array.isArray(streamMeta.live_history_links)) {
          for (const link of streamMeta.live_history_links as HistoryRowLink[]) {
            if (typeof link?.live_id !== "string" || typeof link?.history_row_id !== "string") {
              console.error("Invalid history row links");
              continue;
            }
            links.push(link);
          }
        }
        useChatRuntimeStore.getState().linkLiveHistory(links);
      }
      if (parsed?.uploaded) {
        appendLocalMessage("system", `上传成功：${parsed.filename || "文件"} → ${parsed.path}`);
      }
      const isConnectionWelcome = message.content === WS_CONNECTION_WELCOME_TEXT
        && message.index == null && message.is_system_status !== true;
      if (!isConnectionWelcome && !isProtocolMeta && !parsed?.uploaded && (message.is_system_status || !parsed)) {
        const hasIndex = Number.isSafeInteger(message.index) && (message.index ?? -1) >= 0;
        const liveId = hasIndex ? `system:${message.index}` : generateUUID();
        useChatRuntimeStore.getState().appendLiveMessage({
          role: "system",
          content: message.content,
          id: liveId,
          messageIndex: message.index,
          isSystemStatus: message.is_system_status,
        }, false, hasIndex ? `history:${message.index}:message` : undefined);
      }
    }
    sessionRef.current?.handleMessage(message);
    subagentRef.current.handleMessage(message, sessionRef.current?.sessionId ?? "");
  }, [appendLocalMessage, handleHistorySync, receiveUsageSnapshot]);

  /**
   * WebSocket 入站消息统一入口。
   * 解码层（wsMessageDecoder）已完成 JSON 解析、流式结构校验与未知类型丢弃；
   * 此处按判别联合的 type 字面量分流：流式事件直接消费，非流事件交给 helpers。
   */
  const handleMessage = useCallback((message: WSMessage) => {
    if (message.type === WS_IN.SYSTEM && typeof message.content === "string") {
      let rotation: Record<string, unknown> | undefined;
      try {
        const data = objectValue(JSON.parse(message.content));
        if (data.action === "session_rotated") rotation = data;
      } catch {
        // 普通 SYSTEM 文本由后续消息分流处理。
      }
      if (rotation) {
        const currentSid = connectionSessionRef.current;
        if (currentSid && rotation.old_sid === currentSid && typeof rotation.new_sid === "string"
          && rotation.new_sid.trim() && message.session_id === rotation.new_sid && rotation.new_sid !== currentSid) {
          sessionRef.current?.handleMessage(message);
        }
        return;
      }
    }
    if (!connectionSessionRef.current && message.session_id
      && (message.type === WS_IN.HISTORY_SYNC
        || (message.type === WS_IN.SYSTEM && message.content === WS_CONNECTION_WELCOME_TEXT
          && message.index == null && message.is_system_status !== true))) {
      acceptSession(message.session_id);
    }
    switch (message.type) {
      case WS_IN.LLM_PROFILE_CHANGED:
      case WS_IN.APPROVAL_PROFILE_CHANGED:
      case WS_IN.METADATA_PROFILE_CHANGED:
      case WS_IN.TOOLCHAIN_SUMMARY_PROFILE_CHANGED:
      case WS_IN.MODALITY_PROFILE_CHANGED:
        break;
      default:
        if (message.session_id && message.session_id !== connectionSessionRef.current) return;
    }
    if (message.type === WS_IN.USER_MESSAGE_DELIVERY) {
      const state = useChatRuntimeStore.getState();
      const before = state.pendingMessages[message.client_message_id];
      state.applyUserMessageDelivery(message);
      const after = useChatRuntimeStore.getState().pendingMessages[message.client_message_id];
      const failure = after
        ? after.targetSessions.find((id) => after.targetOutcomes[id].status === "rejected"
          && before?.targetOutcomes[id]?.status !== "rejected")
        : before ? message.targets.find((target) => target.status === "rejected"
          && before.targetOutcomes[target.target_session_id]?.status !== "rejected")?.target_session_id : undefined;
      if (failure) sessionRef.current?.showOperationNotice({ kind: "error", message:
        `${inputTargetLabels.failed}: ${failure} · ${after?.targetOutcomes[failure].reason
          ?? message.targets.find((target) => target.target_session_id === failure)?.reason ?? ""}`.slice(0, INPUT_DELIVERY_PREVIEW_LIMIT) });
      return;
    }
    if (message.type === WS_IN.HISTORY_UPDATED) {
      if (message.session_id !== useChatRuntimeStore.getState().sessionId) return;
      frameBufferRef.current?.flush();
      frameBufferRef.current?.cancel();
      void chatRuntimeController.reloadHistory(message.session_id);
      return;
    }
    if (message.type === WS_IN.STREAM_DELTA) {
      frameBufferRef.current?.push(message);
      return;
    }
    if (message.type === WS_IN.STREAM_DONE) {
      frameBufferRef.current?.flush();
      // stream_id 由解码层校验保证非空，不再猜测缺失 stream_id
      const streamId = message.stream_id;
      const store = useChatRuntimeStore.getState();
      const content = typeof message.content === "string" ? message.content : undefined;
      const finishReason = message.finish_reason || "stop";
      if (message.discard) store.finishStream(streamId, undefined, undefined, false, finishReason, { discard: true });
      else if (hasMountedChatList()) store.queueStreamFinish(streamId, content, message.metrics, finishReason);
      else store.finishStream(streamId, content, message.metrics, false, finishReason);
      return;
    }
    handleNonStreamMessage(message);
  }, [acceptSession, handleNonStreamMessage]);

  const newChat = useCallback(() => {
    frameBufferRef.current?.cancel();
    connectionSessionRef.current = null;
    window.history.replaceState({}, "", "/");
    sessionTransitionRef.current = true;
    advanceTargetScope("");
    conn.disconnect();
    sessionRef.current?.newChat();
    chatRuntimeController.beginSession("");
    conn.connect();
  }, [conn.connect, conn.disconnect]);

  const switchSession = useCallback((sid: string) => {
    if (sessionRef.current?.sessionId === sid) return;
    frameBufferRef.current?.cancel();
    connectionSessionRef.current = null;
    sessionTransitionRef.current = true;
    advanceTargetScope(sid);
    window.history.replaceState({}, "", `/?session=${encodeURIComponent(sid)}`);
    conn.disconnect();
    sessionRef.current?.switchSession(sid);
    chatRuntimeController.beginSession(sid);
    conn.connect(sid);
  }, [conn.connect, conn.disconnect]);

  const enterColloquy = useCallback(() => switchSession(COLLOQUY_SID), [switchSession]);

  const onOpen = useCallback((resumeSid: string | null) => {
    frameBufferRef.current?.cancel();
    connectionSessionRef.current = null;
    if (resumeSid) acceptSession(resumeSid);
    else advanceTargetScope("");
    void llmProfilesRef.current.refreshProfiles().catch(() => {});
    void llmProfilesRef.current.refreshSessionSelection();
    sessionRef.current?.setApprovalModeSyncStatus("loading");
    if (sessionRef.current) sessionRef.current.ignoreStaleRef.current = false;
    sessionRef.current?.fetchSessions();
  }, [acceptSession, advanceTargetScope]);

  const onClose = useCallback(() => {
    frameBufferRef.current?.cancel();
    connectionSessionRef.current = null;
    // 断线不等同于 Loop 空闲；活动轮询在重连后负责恢复权威状态。
    sessionRef.current?.setApprovalModeSyncStatus("unavailable");
    advanceTargetScope(sessionRef.current?.sessionId || "");
    const state = useChatRuntimeStore.getState();
    const hadPending = Object.values(state.pendingMessages).some((item) =>
      item.targetSessions.some((id) => item.targetOutcomes[id].status === "pending"));
    const hadConsumptionWait = Object.values(state.pendingMessages).some((item) => item.mainConsumption === "waiting");
    state.markPendingDeliveriesUnknown();
    if (hadPending || hadConsumptionWait) sessionRef.current?.showOperationNotice({ kind: "warning",
      message: hadPending ? inputTargetLabels.unknown : inputTargetLabels.consumptionUnknown });
  }, []);

  const onSessionDeleted = useCallback(() => {
    const deletedSid = sessionRef.current?.sessionId;
    if (deletedSid) llmProfilesRef.current.forgetSessionSelection(deletedSid);
    if (deletedSid === COLLOQUY_SID) return;
    switchSession(COLLOQUY_SID);
  }, [switchSession]);

  useEffect(() => {
    conn.setHandlers({
      onOpen,
      onMessage: handleMessage,
      onClose,
      onSessionDeleted,
      onTransportDiagnostic: reportTransportDiagnostic,
    });
  }, [conn, handleMessage, onClose, onOpen, onSessionDeleted, reportTransportDiagnostic]);

  useEffect(() => {
    conn.connect();
    return () => {
      frameBufferRef.current?.cancel();
      connectionSessionRef.current = null;
      chatRuntimeController.abortAll();
      targetScopeRef.current = { sessionId: "", epoch: targetScopeRef.current.epoch + 1 };
      useChatRuntimeStore.getState().markPendingDeliveriesUnknown();
      conn.disconnect();
    };
  }, [conn.connect, conn.disconnect]);

  useEffect(() => {
    if (conn.sessionLocked) session.fetchSessions();
  }, [conn.sessionLocked, session.fetchSessions]);

  useEffect(() => {
    if (session.sessionId) fetchToolResourcesRef.current(session.sessionId);
  }, [session.sessionId]);

  const subagentSessions = useMemo(
    () => subagent.subagentSessionsMap[session.sessionId] || {},
    [session.sessionId, subagent.subagentSessionsMap],
  );

  const getSubagentInputBlock = (id: string) => {
    const scope = targetScopeRef.current;
    const blocked = subagentInputBlock(scope, subagent.targetSnapshot, id);
    if (blocked === "unavailable") return blocked;
    if (!conn.connected) return "disconnected";
    if (scope.sessionId !== session.sessionId) return "syncing";
    return blocked;
  };

  const submitUserMessage = useCallback((sid: string, targetId: string, blocks: ContentBlock[]): boolean => {
    if (!blocks.length) return false;
    const runtime = useChatRuntimeStore.getState();
    const currentSession = sessionRef.current;
    const currentConnection = connRef.current;
    if (!currentSession || currentConnection.wsRef.current?.readyState !== WebSocket.OPEN) return false;
    const scope = targetScopeRef.current;
    if (sessionTransitionRef.current || !sid || runtime.sessionId !== sid || currentSession.sessionId !== sid
      || connectionSessionRef.current !== sid || scope.sessionId !== sid) {
      currentSession.showOperationNotice({ kind: "warning", message: inputTargetLabels.switchingSession });
      return false;
    }
    if (currentSession.sessions.some((item) => item.id === sid && item.status === "archived")) return false;

    const sendsToMain = targetId === MAIN_INPUT_TARGET;
    let profileName = "";
    let characterFields: { visible_characters?: string[]; response_characters?: string[] } = {};
    if (sendsToMain) {
      const selection = inputTargetsRef.current.prepareSend();
      if (!selection) return false;
      const manager = llmProfilesRef.current;
      if (manager.sessionId !== sid) {
        currentSession.showOperationNotice({ kind: "warning", message: inputTargetLabels.syncRoster });
        return false;
      }
      const selectedName = manager.toProfileName(sid);
      if (!selectedName) {
        currentSession.showOperationNotice({ kind: "warning", message: manager.selectionError
          || (manager.selectionStatus === "loading" ? "正在读取该会话的模型配置，请稍候。" : "请先在顶部栏选择该会话的待用模型。") });
        return false;
      }
      profileName = selectedName;
      if (readInputEnvironment().roster.names.length > 0) {
        characterFields = { visible_characters: selection.visibleCharacters, response_characters: selection.responseCharacters };
      }
    } else {
      const blocked = subagentInputBlock(scope, subagentRef.current.readTargetSnapshot(scope), targetId);
      if (blocked) {
        currentSession.showOperationNotice({ kind: "warning", message: inputTargetLabels.subagentInputBlock[blocked] });
        return false;
      }
    }
    const targetSessions = [targetId];
    const content: MessageContent = blocks.length === 1 && blocks[0].type === "text" ? blocks[0].text : blocks;
    const requireToolCall = sendsToMain && shouldRequireToolCall(runtime);
    const clientMessageId = generateUUID();
    runtime.addPendingMessage(clientMessageId, content, targetSessions);
    if (sendsToMain) {
      runtime.beginOptimisticMainSessionActivity(clientMessageId, "user_message");
    }
    const releaseUnsentMessage = () => {
      const current = useChatRuntimeStore.getState();
      if (current.sessionId !== sid) return;
      current.discardPendingMessages([clientMessageId]);
      if (sendsToMain) {
        current.cancelOptimisticMainSessionActivity(`local:${clientMessageId}`);
      }
    };
    let sent: boolean;
    try {
      sent = currentConnection.send({
        type: WS_OUT.USER_MESSAGE,
        content,
        target_sessions: targetSessions,
        client_message_id: clientMessageId,
        client_info: collectClientInfo(),
        llm_profile_name: profileName,
        require_tool_call: requireToolCall,
        ...characterFields,
      });
    } catch (cause) {
      releaseUnsentMessage();
      throw cause;
    }
    if (!sent) {
      releaseUnsentMessage();
      return false;
    }
    runtime.markPendingMessageSent(clientMessageId);
    if (requireToolCall) runtime.clearRequireToolCall(sid);
    if (sendsToMain) runtime.setProcessing(true);
    return true;
  }, [readInputEnvironment]);

  const send = useCallback(() => {
    const sid = sessionRef.current?.sessionId;
    const currentUpload = uploadRef.current;
    if (!sid || !currentUpload) return;
    const blocks = extractContentBlocks(currentUpload.inputRef.current, currentUpload.pendingImages,
      currentUpload.pendingAudios, currentUpload.pendingVideos);
    if (!submitUserMessage(sid, MAIN_INPUT_TARGET, blocks)) return;
    useChatRuntimeStore.getState().setDraft("", "");
    currentUpload.clearInputMedia();
  }, [submitUserMessage]);

  const sendSubagentMessage = useCallback((sid: string, subagentId: string, blocks: ContentBlock[]): boolean => {
    if (!subagentId || subagentId === MAIN_INPUT_TARGET) return false;
    return submitUserMessage(sid, subagentId, blocks);
  }, [submitUserMessage]);

  const mergeSessions = useCallback(async (sources: string[]) => {
    const newSid = await session.mergeSessions(sources);
    if (newSid) switchSession(newSid);
  }, [session.mergeSessions, switchSession]);

  const branchSession = useCallback(async (sid: string) => {
    const newSid = await sessionRef.current?.mergeSessions([sid]);
    if (newSid) switchSession(newSid);
  }, [switchSession]);

  const deleteSession = useCallback(async (sid: string) => {
    if (!confirm("确定要删除这个会话吗？此操作不可撤销。")) return;
    const activeSessionAtStart = sessionRef.current?.sessionId;
    try {
      const data = await requestOperation(`/api/sessions/${sid}`, { method: "DELETE" });
      if (data.deleted !== true) throw new Error(errorLabels.invalidResponse);
      llmProfilesRef.current.forgetSessionSelection(sid);
      sessionRef.current?.setSessions((previous) => previous.filter((item) => item.id !== sid));
      if (activeSessionAtStart === sid && sessionRef.current?.sessionId === sid) {
        switchSession(COLLOQUY_SID);
      }
    } catch (error) {
      appendLocalMessage(
        "error",
        `删除会话失败：${error instanceof Error ? error.message : "网络错误"}`,
      );
    }
  }, [appendLocalMessage, switchSession]);

  const setApprovalMode = useCallback((mode: ApprovalMode) => {
    const currentSession = sessionRef.current;
    const currentConnection = connRef.current;
    if (!currentSession || currentSession.approvalModeSyncStatus !== "ready") return;
    if (currentConnection.wsRef.current?.readyState === WebSocket.OPEN) {
      currentConnection.send({ type: WS_OUT.HANDSFREE_MODE, content: mode });
      currentSession.setApprovalModeSyncStatus("loading");
    }
  }, []);

  const interrupt = useCallback(async () => {
    const currentSession = sessionRef.current;
    if (!currentSession?.sessionId || currentSession.interruptStatus === "interrupting") return;
    const scope = { ...currentSession.resourceScope };
    currentSession.setInterruptStatus("interrupting");
    currentSession.clearPendingInteractions();
    const apply = (data: InterruptResponse) => {
      if (!currentSession.isResourceScopeCurrent(scope)) return;
      currentSession.setInterruptStatus(data.status === "cancelled" ? "cancelled" : data.status === "idle" ? "idle" : "failed");
      if (data.status === "cancelled" || data.status === "idle") useChatRuntimeStore.getState().clearMainSessionActivityPlaceholders();
    };
    try {
      apply(decodeInterrupt(await requestOperation(`/api/interrupt/${scope.sessionId}`, { method: "POST" }), scope.sessionId));
    } catch (error) {
      if (!currentSession.isResourceScopeCurrent(scope)) return;
      if (error instanceof HttpResponseError && ((error.status === 409 && error.code === "interrupt_timeout")
        || (error.status === 500 && error.code === "interrupt_failed"))) {
        try {
          const result = decodeInterrupt(error.businessDetail?.result, scope.sessionId);
          if (result.status !== (error.code === "interrupt_timeout" ? "timeout" : "failed")) throw new Error(errorLabels.invalidResponse);
          apply(result);
        } catch {
          currentSession.setInterruptStatus("failed");
        }
      } else currentSession.setInterruptStatus("failed");
      showOperationNoticeForScope(scope, { kind: "error", message: error instanceof Error ? error.message : errorLabels.requestFailed });
    }
  }, [showOperationNoticeForScope]);

  const disgust = useCallback(() => {
    const owner = sessionRef.current;
    if (!owner?.sessionId) return;
    const scope = { ...owner.resourceScope };
    void requestOperation(`/api/disgust/${scope.sessionId}`, { method: "POST" }).then((data) => {
      if (data.disgusted !== true) throw new Error(errorLabels.invalidResponse);
      if (owner.isResourceScopeCurrent(scope)) appendLocalMessage("system", "\u7528\u6237\u8868\u8fbe\u4e86\u5f3a\u70c8\u4e0d\u6ee1");
    }).catch((error: unknown) => showOperationNoticeForScope(scope, { kind: "error", message: error instanceof Error ? error.message : errorLabels.requestFailed }));
  }, [appendLocalMessage, showOperationNoticeForScope]);

  const resume = useCallback(async () => {
    const owner = sessionRef.current;
    if (!owner?.sessionId) return;
    const scope = { ...owner.resourceScope };
    useChatRuntimeStore.getState().beginOptimisticMainSessionActivity(`resume-${Date.now()}`, "resume");
    useChatRuntimeStore.getState().setProcessing(true);
    try {
      const data = await requestOperation(`/api/sessions/${scope.sessionId}/resume`, { method: "POST" });
      if (data.resumed !== true) throw new Error(errorLabels.invalidResponse);
    } catch (error) {
      if (!owner.isResourceScopeCurrent(scope)) return;
      useChatRuntimeStore.getState().clearMainSessionActivityPlaceholders();
      showOperationNoticeForScope(scope, { kind: "error", message: error instanceof Error ? error.message : errorLabels.requestFailed });
    }
  }, [showOperationNoticeForScope]);
  const respondConfirm = useCallback((request: ConfirmRequest | null, action: string, reason?: string, deniedBy?: string) => {
    sessionRef.current?.respondConfirm(request, action, reason, deniedBy);
  }, []);
  const respondAsk = useCallback((request: AskRequest | null, answers?: AskAnswerItem[] | null) => {
    sessionRef.current?.respondAsk(request, answers);
  }, []);

  const editMessage = useCallback(async (id: string, content: MessageContent) => {
    const message = useChatRuntimeStore.getState().contentByRowId[id];
    const owner = sessionRef.current;
    if (typeof message?.messageIndex !== "number" || !owner?.sessionId) return;
    const scope = { ...owner.resourceScope };
    try {
      const data = await requestOperation(`/api/sessions/${scope.sessionId}/messages/${message.messageIndex}`, {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ content }),
      });
      if (data.updated !== true || data.session_id !== scope.sessionId || data.index !== message.messageIndex
        || (typeof data.content !== "string" && !Array.isArray(data.content))
        || !isTokenUsageRecord(data.usage)) throw new Error(errorLabels.invalidResponse);
      if (!owner.isResourceScopeCurrent(scope)) return;
      owner.applyUsageSnapshot(scope.sessionId, data.usage);
      const savedContent = data.content as MessageContent;
      useChatRuntimeStore.setState((state) => ({ contentByRowId: {
        ...state.contentByRowId, [id]: {
          ...message, content: savedContent, edited: true, replyParts: undefined,
        },
      } }));
    } catch (error) {
      showOperationNoticeForScope(scope, { kind: "error", message: error instanceof Error ? error.message : errorLabels.requestFailed });
    }
  }, [showOperationNoticeForScope]);

  const deleteMessages = useCallback(async (count = 1) => {
    const owner = sessionRef.current;
    if (!owner?.sessionId) return;
    const scope = { ...owner.resourceScope };
    try {
      const data = await requestOperation(`/api/sessions/${scope.sessionId}/messages?count=${count}`, { method: "DELETE" });
      if (data.deleted !== true || data.session_id !== scope.sessionId || !Number.isSafeInteger(data.history_count)
        || (data.history_count as number) < 0 || !isTokenUsageRecord(data.usage)) throw new Error(errorLabels.invalidResponse);
      if (!owner.isResourceScopeCurrent(scope)) return;
      owner.applyUsageSnapshot(scope.sessionId, data.usage);
      frameBufferRef.current?.cancel();
      await chatRuntimeController.invalidateAfterMutation();
    } catch (error) {
      showOperationNoticeForScope(scope, { kind: "error", message: error instanceof Error ? error.message : errorLabels.requestFailed });
    }
  }, [showOperationNoticeForScope]);

  const deleteSingleMessage = useCallback(async (index: number) => {
    const owner = sessionRef.current;
    if (!owner?.sessionId) return;
    const scope = { ...owner.resourceScope };
    try {
      const data = await requestOperation(`/api/sessions/${scope.sessionId}/messages/single?index=${index}`, { method: "DELETE" });
      if (data.deleted !== true || data.session_id !== scope.sessionId || !Number.isSafeInteger(data.history_count)
        || (data.history_count as number) < 0 || !isTokenUsageRecord(data.usage)) throw new Error(errorLabels.invalidResponse);
      if (!owner.isResourceScopeCurrent(scope)) return;
      owner.applyUsageSnapshot(scope.sessionId, data.usage);
      frameBufferRef.current?.cancel();
      await chatRuntimeController.invalidateAfterMutation();
    } catch (error) {
      showOperationNoticeForScope(scope, { kind: "error", message: error instanceof Error ? error.message : errorLabels.requestFailed });
    }
  }, [showOperationNoticeForScope]);

  const regenerateResponse = useCallback(async (messageIndex: number) => {
    const sid = sessionRef.current?.sessionId;
    const manager = llmProfilesRef.current;
    const profileName = sid ? manager.toProfileName(sid) : null;
    if (sessionTransitionRef.current || !sid || manager.sessionId !== sid
      || useChatRuntimeStore.getState().sessionId !== sid || !profileName) {
      sessionRef.current?.showOperationNotice({ kind: "warning", message: "请等待会话就绪，并在顶部栏选择待用模型后重新生成。" });
      return;
    }
    const socket = connRef.current.wsRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      sessionRef.current?.showOperationNotice({
        kind: "warning",
        message: "\u8bf7\u7b49\u5f85\u8fde\u63a5\u6062\u590d\u540e\u91cd\u65b0\u751f\u6210",
      });
      return;
    }
    const runtime = useChatRuntimeStore.getState();
    if (isMainSessionBusyForToolCall(runtime)) {
      sessionRef.current?.showOperationNotice({
        kind: "warning",
        message: TOOL_CALL_REQUIREMENT_LABELS.busyRegenerateNotice,
      });
      return;
    }
    const requireToolCall = runtime.requireToolCall;
    const sequence = ++regenerateRequestSequenceRef.current;
    const localId = `regenerate-${sequence}-${messageIndex}-${Date.now()}`;
    const optimisticActivityId = `local:${localId}`;
    useChatRuntimeStore.getState().beginOptimisticMainSessionActivity(localId, "regenerate");
    useChatRuntimeStore.getState().setProcessing(true);
    const request = {
      sequence,
      sessionId: sid,
      socket,
      messageIndex,
      optimisticActivityId: useChatRuntimeStore.getState().mainSessionActivity?.activity_id === optimisticActivityId
        ? optimisticActivityId : null,
      trimConfirmed: false,
    };
    regenerateRequestRef.current = request;
    const ownsRequest = () => regenerateRequestRef.current === request
      && regenerateRequestSequenceRef.current === sequence
      && sessionRef.current?.sessionId === sid
      && useChatRuntimeStore.getState().sessionId === sid
      && connRef.current.wsRef.current === socket;
    const cancelUnconfirmedPlaceholder = () => {
      if (!request.trimConfirmed && request.optimisticActivityId) {
        useChatRuntimeStore.getState().cancelOptimisticMainSessionActivity(request.optimisticActivityId);
      }
    };
    try {
      const responsePromise = requestOperation(`/api/sessions/${encodeURIComponent(sid)}/regenerate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message_index: messageIndex,
          llm_profile_name: profileName,
          require_tool_call: requireToolCall,
        }),
      });
      if (requireToolCall) runtime.clearRequireToolCall(sid);
      const data = await responsePromise;
      if (!ownsRequest()) return;
      if (data.regenerate !== true) throw new Error(errorLabels.invalidResponse);
    } catch (cause) {
      if (!ownsRequest()) return;
      cancelUnconfirmedPlaceholder();
      if (cause instanceof HttpResponseError && cause.code === "regeneration_interrupted") return;
      if (cause instanceof HttpResponseError && cause.code === "regeneration_failed"
        && cause.businessDetail?.history_status_written === true) {
        if (request.trimConfirmed) void chatRuntimeController.refreshCommittedTail(sid);
        else void chatRuntimeController.reloadHistory(sid);
        return;
      }
      sessionRef.current?.showOperationNotice({
        kind: "error",
        message: `\u91cd\u65b0\u751f\u6210\u8bf7\u6c42\u5931\u8d25\uff1a${cause instanceof Error ? cause.message : "\u7f51\u7edc\u9519\u8bef"}`,
      });
    } finally {
      // 只释放仍由本次持有的请求记录，不改变服务端活动或新请求的状态。
      if (regenerateRequestRef.current === request) regenerateRequestRef.current = null;
    }
  }, [appendLocalMessage]);

  const updateMessageVisibility = useCallback(async (messageId: string, visibleCharacters: string[]) => {
    const message = useChatRuntimeStore.getState().contentByRowId[messageId];
    const owner = sessionRef.current;
    if (typeof message?.messageIndex !== "number" || !owner?.sessionId) return;
    const scope = { ...owner.resourceScope };
    try {
      const data = await requestOperation(`/api/sessions/${scope.sessionId}/messages/${message.messageIndex}`, {
        method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ visible_characters: visibleCharacters }),
      });
      if (data.updated !== true || data.session_id !== scope.sessionId || data.index !== message.messageIndex
        || !Array.isArray(data.visible_characters) || !data.visible_characters.every((item) => typeof item === "string")) {
        throw new Error(errorLabels.invalidResponse);
      }
      if (!owner.isResourceScopeCurrent(scope)) return;
      const savedVisibility = data.visible_characters as string[];
      useChatRuntimeStore.setState((state) => ({ contentByRowId: {
        ...state.contentByRowId, [messageId]: { ...message, visibleCharacters: savedVisibility },
      } }));
    } catch (error) {
      showOperationNoticeForScope(scope, { kind: "error", message: error instanceof Error ? error.message : errorLabels.requestFailed });
    }
  }, [showOperationNoticeForScope]);

  useEffect(() => {
    if (!session.sessionId) return;
    const sid = session.sessionId;
    const fetchTasks = () => {
      const owner = sessionRef.current;
      if (!owner || owner.sessionId !== sid) return;
      const scope = { sessionId: sid, generation: owner.resourceScope.generation };
      const shellToken = owner.shellResource.beginRequest();
      const cronToken = owner.cronResource.beginRequest();
      if (shellToken) {
        fetchJsonWithTimeout(
          `/api/sessions/${sid}/shells`, { signal: shellToken.signal },
          { timeoutMs: CRITICAL_TIMEOUT_MS, phase: "shells" },
          (payload) => decodeSessionShells(payload, sid),
        ).then((shells) => {
          if (owner.isResourceScopeCurrent(scope)) owner.shellResource.completeRequest(shellToken, shells);
        }).catch((error: unknown) => {
          if (owner.isResourceScopeCurrent(scope)) owner.shellResource.failRequest(shellToken, error instanceof Error ? error.message : errorLabels.requestFailed);
        });
      }
      if (cronToken) {
        fetchJsonWithTimeout(
          `/api/sessions/${sid}/cron-tasks`, { signal: cronToken.signal },
          { timeoutMs: CRITICAL_TIMEOUT_MS, phase: "cron-tasks" },
          (payload) => decodeSessionCronTasks(payload),
        ).then((tasks) => {
          if (owner.isResourceScopeCurrent(scope)) owner.cronResource.completeRequest(cronToken, tasks);
        }).catch((error: unknown) => {
          if (owner.isResourceScopeCurrent(scope)) owner.cronResource.failRequest(cronToken, error instanceof Error ? error.message : errorLabels.requestFailed);
        });
      }
      fetchToolResourcesRef.current(sid);
    };
    fetchTasks();
    const interval = setInterval(fetchTasks, TIMING.TASK_POLL_INTERVAL);
    return () => clearInterval(interval);
  }, [session.sessionId]);

  useEffect(() => {
    if (!session.sessionId) return;
    const current = new URLSearchParams(window.location.search).get("session");
    if (current !== session.sessionId) {
      window.history.replaceState({}, "", `/?session=${session.sessionId}`);
    }
  }, [session.sessionId]);

  return {
    inputTargets,
    refreshInputTargets,
    isResourceScopeCurrent,
    showOperationNoticeForScope,
    status: conn.status,
    waiting: processing,
    pendingConfirms: session.pendingConfirms,
    pendingAsks: session.pendingAsks,
    sessionId: session.sessionId,
    usage: session.usage,
    agentUsage,
    isMultiAgent,
    primaryAgentName,
    sessions: session.sessions,
    setSessions: session.setSessions,
    searchQuery: session.searchQuery,
    setSearchQuery: session.setSearchQuery,
    uploading: upload.uploading,
    approvalMode: session.approvalMode,
    approvalModeSyncStatus: session.approvalModeSyncStatus,
    taskProgress: session.taskProgress,
    dynamicEndpoints: session.dynamicEndpoints,
    subagentSessions,
    llmModelName: llmProfiles.activeProfile?.model ?? "",
    llmProfiles,
    approvalModelName: llmProfiles.approvalProfileName ?? "",
    approvalModelAvailable: llmProfiles.approvalProfileState.available,
    mergeMode: session.mergeMode,
    setMergeMode: session.setMergeMode,
    selectedForMerge: session.selectedForMerge,
    setSelectedForMerge: session.setSelectedForMerge,
    shells: session.shells,
    setShells: session.setShells,
    cronTasks: session.cronTasks,
    setCronTasks: session.setCronTasks,
    resourceSnapshots: session.resourceSnapshots,
    resourceScope: session.resourceScope,
    subagentIdleCountdown: subagent.subagentIdleCountdown,
    terminatingSessions: session.terminatingSessions,
    generatingTitleSessions: session.generatingTitleSessions,
    generatingTagSessions: session.generatingTagSessions,
    generatingSummarySessions: session.generatingSummarySessions,
    operationNotice: session.operationNotice,
    dismissOperationNotice: session.dismissOperationNotice,
    pendingImages: upload.pendingImages,
    pendingAudios: upload.pendingAudios,
    pendingVideos: upload.pendingVideos,
    allTags: session.allTags,
    agents: session.agents,
    ignoreStaleRef: session.ignoreStaleRef,
    lastRecvAtRef: conn.lastRecvAtRef,
    lastPongAtRef: conn.lastPongAtRef,
    recvTick: conn.recvTick,
    send,
    sendSubagentMessage,
    getSubagentInputBlock,
    handleFileUpload: upload.handleFileUpload,
    handleFileInputChange: upload.handleFileInputChange,
    handleUploadClick: upload.handleUploadClick,
    removePendingImage: upload.removePendingImage,
    handlePasteImages: upload.handlePasteImages,
    removePendingAudio: upload.removePendingAudio,
    handlePasteAudios: upload.handlePasteAudios,
    removePendingVideo: upload.removePendingVideo,
    handlePasteVideos: upload.handlePasteVideos,
    inputRef: upload.inputRef,
    fileInputRef: upload.fileInputRef,
    newChat,
    enterColloquy,
    switchSession,
    deleteSession,
    autoTitleSession: session.autoTitleSession,
    autoTagSession: session.autoTagSession,
    regenerateSummary: session.regenerateSummary,
    terminateSession: session.terminateSession,
    togglePinSession: session.togglePinSession,
    renamingSessionId: session.renamingSessionId,
    setRenamingSessionId: session.setRenamingSessionId,
    renameSession: session.renameSession,
    mergeSessions,
    branchSession,
    toggleMergeSelect: session.toggleMergeSelect,
    respondConfirm,
    respondAsk,
    setApprovalMode,
    interrupt,
    disgust,
    resume,
    editMessage,
    deleteMessages,
    deleteSingleMessage,
    regenerateResponse,
    updateMessageVisibility,
    interruptStatus: session.interruptStatus,
    fetchSessions: session.fetchSessions,
    fetchAllTags: session.fetchAllTags,
    updateSessionTags: session.updateSessionTags,
    isReady: conn.status === "已连接",
    sessionLocked: conn.sessionLocked,
    retryConnect: conn.retryConnect,
    sidebarItems: session.sidebarItems,
    expandedClusters: session.expandedClusters,
    toggleCluster: session.toggleCluster,
  };
}
