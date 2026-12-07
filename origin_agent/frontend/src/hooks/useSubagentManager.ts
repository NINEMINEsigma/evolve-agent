import { useCallback, useRef, useState } from "react";
import type { SubagentMessage, SubagentSession, SubagentSnapshotResponse, WSMessage } from "../types";
import type { InputTargetScope, SubagentSnapshotToken, SubagentTargetSnapshot } from "../features/inputTargets/types";
import { isInteractiveSubagent, sameTargetScope } from "../features/inputTargets/inputTargetSelection";
import { decodeSubagentUpdate } from "../features/subagents/subagentProtocol";

type SessionMap = Record<string, Record<string, SubagentSession>>;

function isStartupFeedback(message: SubagentMessage): boolean {
  return message.role === "status" && message.content === "started";
}

function feedbackKey(message: SubagentMessage): string | undefined {
  if (message.role === "user" && message.history_index != null) return `user:${message.history_index}`;
  if ((message.role === "tool_call" || message.role === "tool_result") && message.tool_call_id) {
    return `${message.role}:${message.tool_call_id}`;
  }
  return undefined;
}

function mergeFeedback(previous: SubagentMessage[], incoming: SubagentMessage[]): SubagentMessage[] {
  const result = [...previous];
  const indexes = new Map<string, number>();
  result.forEach((item, index) => {
    const key = feedbackKey(item);
    if (key !== undefined) indexes.set(key, index);
  });
  for (const item of incoming) {
    if (item.role === "countdown" || isStartupFeedback(item) || (item.role === "status" && !item.content)) continue;
    const key = feedbackKey(item);
    const position = key === undefined ? undefined : indexes.get(key);
    if (position === undefined) {
      if (key !== undefined) indexes.set(key, result.length);
      result.push(item);
    } else if (item.role !== "user") {
      result[position] = { ...result[position], ...item };
    } else if (!result[position].context_ready || item.context_ready) {
      result[position] = item;
    }
  }
  return result;
}

export interface SubagentManager {
  subagentSessionsMap: SessionMap;
  setSubagentSessionsMap: React.Dispatch<React.SetStateAction<SessionMap>>;
  subagentIdleCountdown: number | null;
  setSubagentIdleCountdown: React.Dispatch<React.SetStateAction<number | null>>;
  handleMessage: (msg: WSMessage, currentSessionId: string) => void;
  targetSnapshot: SubagentTargetSnapshot;
  beginTargetScope: (scope: InputTargetScope) => void;
  beginSnapshot: (scope: InputTargetScope) => SubagentSnapshotToken;
  mergeSnapshot: (token: SubagentSnapshotToken, data: SubagentSnapshotResponse) => boolean;
  failSnapshot: (token: SubagentSnapshotToken, reason: string) => void;
  readTargetSnapshot: (scope: InputTargetScope) => SubagentTargetSnapshot;
}

function unknownWait(sessions: Record<string, SubagentSession>): Record<string, SubagentSession> {
  return Object.fromEntries(Object.entries(sessions).map(([id, entry]) => [id, { ...entry, reply_wait: null }]));
}

export function useSubagentManager(): SubagentManager {
  const [subagentSessionsMap, publishSessionMap] = useState<SessionMap>({});
  const sessionsRef = useRef(subagentSessionsMap);
  const [targetSnapshot, publishTargetSnapshot] = useState<SubagentTargetSnapshot>({
    scope: { sessionId: "", epoch: 0 }, status: "loading", sessions: {},
    confirmedRunningIds: new Set(), confirmedUnavailableIds: new Set(), error: null,
  });
  const targetRef = useRef(targetSnapshot);
  const revisionRef = useRef(0);
  const publicationRef = useRef(0);
  const requestRef = useRef(0);
  const removedRef = useRef(new Set<string>());
  const [subagentIdleCountdown, setSubagentIdleCountdown] = useState<number | null>(null);

  const publishTarget = useCallback((next: SubagentTargetSnapshot) => {
    targetRef.current = next;
    publishTargetSnapshot(next);
  }, []);
  const publishMap = useCallback((next: SessionMap) => {
    sessionsRef.current = next;
    publishSessionMap(next);
  }, []);
  const setSubagentSessionsMap = useCallback<SubagentManager["setSubagentSessionsMap"]>((update) => {
    const next = typeof update === "function" ? update(sessionsRef.current) : update;
    publishMap(next);
    const current = targetRef.current;
    publishTarget({ ...current, sessions: next[current.scope.sessionId] || {} });
  }, [publishMap, publishTarget]);
  const beginTargetScope = useCallback((scope: InputTargetScope) => {
    revisionRef.current = 0;
    publicationRef.current = 0;
    requestRef.current += 1;
    removedRef.current.clear();
    const next = { ...sessionsRef.current };
    for (const id of new Set([targetRef.current.scope.sessionId, scope.sessionId])) {
      if (next[id]) next[id] = unknownWait(next[id]);
    }
    publishMap(next);
    setSubagentIdleCountdown(null);
    publishTarget({ scope, status: "loading", sessions: next[scope.sessionId] || {},
      confirmedRunningIds: new Set(), confirmedUnavailableIds: new Set(), error: null });
  }, [publishMap, publishTarget]);
  const beginSnapshot = useCallback((scope: InputTargetScope): SubagentSnapshotToken => {
    if (!sameTargetScope(scope, targetRef.current.scope)) return { ...scope, requestSequence: -1, wsRevision: -1 };
    const requestSequence = ++requestRef.current;
    publishTarget({ ...targetRef.current, status: "loading", error: null });
    return { ...scope, requestSequence, wsRevision: revisionRef.current };
  }, [publishTarget]);
  const failSnapshot = useCallback((token: SubagentSnapshotToken, reason: string) => {
    if (!sameTargetScope(token, targetRef.current.scope) || token.requestSequence !== requestRef.current) return;
    publishTarget({ ...targetRef.current, status: "error", error: reason });
  }, [publishTarget]);
  const readTargetSnapshot = useCallback((scope: InputTargetScope): SubagentTargetSnapshot => {
    if (sameTargetScope(scope, targetRef.current.scope)) return targetRef.current;
    return { scope, status: "loading", sessions: unknownWait(sessionsRef.current[scope.sessionId] || {}),
      confirmedRunningIds: new Set(), confirmedUnavailableIds: new Set(), error: null };
  }, []);

  const mergeSnapshot = useCallback<SubagentManager["mergeSnapshot"]>((token, data) => {
    if (data.session_id !== token.sessionId || !sameTargetScope(token, targetRef.current.scope)
      || token.requestSequence !== requestRef.current || token.wsRevision !== revisionRef.current
      || data.publication_sequence < publicationRef.current) return false;
    const sessions = Object.fromEntries(Object.entries(data.subagents).map(([id, session]) => [id, {
      ...session, feedback: session.feedback.filter((item) => !isStartupFeedback(item)),
    }]));
    const previous = sessionsRef.current[token.sessionId] || {};
    for (const id of Object.keys(previous)) {
      if (!Object.prototype.hasOwnProperty.call(sessions, id)) removedRef.current.add(id);
    }
    publicationRef.current = data.publication_sequence;
    publishMap({ ...sessionsRef.current, [token.sessionId]: sessions });
    publishTarget({ scope: targetRef.current.scope, status: "ready", sessions, error: null,
      confirmedRunningIds: new Set(Object.values(sessions).filter(isInteractiveSubagent).map((item) => item.session_id)),
      confirmedUnavailableIds: new Set(Object.values(sessions).filter((item) => !isInteractiveSubagent(item)).map((item) => item.session_id)),
    });
    return true;
  }, [publishMap, publishTarget]);

  const handleMessage = useCallback((msg: WSMessage, currentSessionId: string) => {
    if (msg.type !== "subagent_update") return;
    const parentId = msg.session_id;
    const current = targetRef.current;
    if (!parentId || parentId !== currentSessionId || parentId !== current.scope.sessionId) return;
    try {
      const data = decodeSubagentUpdate(JSON.parse(msg.result ?? ""));
      if (data.publication_sequence <= publicationRef.current) return;
      const subId = data.session_id;
      const previous = sessionsRef.current[parentId] || {};
      const existing = previous[subId];
      if (removedRef.current.has(subId) || (existing?.reply_wait !== null && existing
        && existing.status !== "running" && data.status === "running")) return;
      if (existing?.reply_wait && data.reply_wait && (data.reply_wait.revision < existing.reply_wait.revision
        || (data.reply_wait.revision === existing.reply_wait.revision
          && data.reply_wait.waiting !== existing.reply_wait.waiting))) {
        throw new Error("Invalid child wait transition");
      }
      const sessions = { ...previous };
      const runningIds = new Set(current.confirmedRunningIds);
      const unavailableIds = new Set(current.confirmedUnavailableIds);
      if (data._removed) {
        removedRef.current.add(subId);
        delete sessions[subId];
        runningIds.delete(subId);
        unavailableIds.add(subId);
        if (Object.keys(sessions).length === 0) setSubagentIdleCountdown(null);
      } else {
        const { publication_sequence: _sequence, _removed, ...session } = data;
        sessions[subId] = { ...session, feedback: mergeFeedback(existing?.feedback || [], data.feedback) };
        if (isInteractiveSubagent(session)) {
          runningIds.add(subId);
          unavailableIds.delete(subId);
        } else {
          runningIds.delete(subId);
          unavailableIds.add(subId);
        }
        const countdown = data.feedback.find((item) => item.role === "countdown");
        if (typeof countdown?.content === "string") {
          const value = parseInt(countdown.content, 10);
          if (Number.isFinite(value)) setSubagentIdleCountdown(value);
        }
      }
      publicationRef.current = data.publication_sequence;
      revisionRef.current += 1;
      publishMap({ ...sessionsRef.current, [parentId]: sessions });
      publishTarget({ ...current, sessions, confirmedRunningIds: runningIds, confirmedUnavailableIds: unavailableIds });
    } catch {
      console.error("Invalid subagent update payload");
    }
  }, [publishMap, publishTarget]);

  return { subagentSessionsMap, setSubagentSessionsMap, subagentIdleCountdown, setSubagentIdleCountdown,
    handleMessage, mergeSnapshot, targetSnapshot, beginTargetScope, beginSnapshot, failSnapshot, readTargetSnapshot };
}
