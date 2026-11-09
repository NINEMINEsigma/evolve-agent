import { useCallback, useRef, useState } from "react";
import { SubagentMessage, SubagentSession, WSMessage } from "../types";
import { CONTENT_PREVIEW_LEN } from "../constants/session";
import { contentToText } from "../features/chat/messageCollapse";
import type { InputTargetScope, SubagentSnapshotToken, SubagentTargetSnapshot } from "../features/inputTargets/types";
import { isInteractiveSubagent, sameTargetScope } from "../features/inputTargets/inputTargetSelection";

function isSubagentStartupFeedback(message: SubagentMessage): boolean {
  return message.role === "status" && message.content === "started";
}

function subagentFeedbackKey(message: SubagentMessage): string {
  if ((message.role === "tool_call" || message.role === "tool_result") && message.tool_call_id) {
    return JSON.stringify([message.role, message.tool_call_id]);
  }
  return JSON.stringify([
    message.role,
    contentToText(message.content ?? "").slice(0, CONTENT_PREVIEW_LEN),
    message.tool_call_id || "",
  ]);
}

function requireToolResultErrorFlag(message: SubagentMessage): void {
  if (message.role === "tool_result" && typeof message.is_error !== "boolean") {
    throw new Error("Subagent tool_result requires a boolean is_error");
  }
}

export interface SubagentManager {
  subagentSessionsMap: Record<string, Record<string, SubagentSession>>;
  setSubagentSessionsMap: React.Dispatch<React.SetStateAction<Record<string, Record<string, SubagentSession>>>>;
  subagentIdleCountdown: number | null;
  setSubagentIdleCountdown: React.Dispatch<React.SetStateAction<number | null>>;
  handleMessage: (msg: WSMessage, currentSessionId: string) => void;
  targetSnapshot: SubagentTargetSnapshot;
  beginTargetScope: (scope: InputTargetScope) => void;
  beginSnapshot: (scope: InputTargetScope) => SubagentSnapshotToken;
  mergeSnapshot: (token: SubagentSnapshotToken, data: { subagents?: Record<string, SubagentSession> }) => boolean;
  failSnapshot: (token: SubagentSnapshotToken, reason: string) => void;
  readTargetSnapshot: (scope: InputTargetScope) => SubagentTargetSnapshot;
}

export function useSubagentManager(): SubagentManager {
  const [subagentSessionsMap, publishSessionMap] = useState<Record<string, Record<string, SubagentSession>>>({});
  const sessionsRef = useRef(subagentSessionsMap);
  const [targetSnapshot, publishTargetSnapshot] = useState<SubagentTargetSnapshot>({
    scope: { sessionId: "", epoch: 0 }, status: "loading", sessions: {},
    confirmedRunningIds: new Set(), confirmedUnavailableIds: new Set(), error: null,
  });
  const targetRef = useRef(targetSnapshot);
  const revisionRef = useRef(0);
  const requestRef = useRef(0);
  const publishTarget = useCallback((next: SubagentTargetSnapshot) => {
    targetRef.current = next;
    publishTargetSnapshot(next);
  }, []);
  const setSubagentSessionsMap = useCallback<SubagentManager["setSubagentSessionsMap"]>((update) => {
    const next = typeof update === "function" ? update(sessionsRef.current) : update;
    sessionsRef.current = next;
    publishSessionMap(next);
    const current = targetRef.current;
    publishTarget({ ...current, sessions: next[current.scope.sessionId] || {} });
  }, [publishTarget]);
  const beginTargetScope = useCallback((scope: InputTargetScope) => {
    revisionRef.current = 0;
    requestRef.current += 1;
    publishTarget({ scope, status: "loading", sessions: sessionsRef.current[scope.sessionId] || {},
      confirmedRunningIds: new Set(), confirmedUnavailableIds: new Set(), error: null });
  }, [publishTarget]);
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
    return { scope, status: "loading", sessions: sessionsRef.current[scope.sessionId] || {},
      confirmedRunningIds: new Set(), confirmedUnavailableIds: new Set(), error: null };
  }, []);
  const [subagentIdleCountdown, setSubagentIdleCountdown] = useState<number | null>(null);

  const mergeSnapshot = useCallback((token: SubagentSnapshotToken, data: { subagents?: Record<string, SubagentSession> }) => {
    if (!data.subagents || !sameTargetScope(token, targetRef.current.scope)
      || token.requestSequence !== requestRef.current || token.wsRevision !== revisionRef.current) return false;
    const sid = token.sessionId;
    for (const session of Object.values(data.subagents)) {
      for (const feedback of session.feedback || []) requireToolResultErrorFlag(feedback);
    }
    const merge = (prevMap: Record<string, Record<string, SubagentSession>>) => {
      const incoming = data.subagents as Record<string, SubagentSession>;
      const prev = prevMap[sid] || {};
      const merged: Record<string, SubagentSession> = {};
      for (const [sKey, snap] of Object.entries(incoming)) {
        const existing = prev[sKey];
        const snapFeedback = (snap.feedback || []).filter(
          (feedback) => !isSubagentStartupFeedback(feedback),
        );
        if (!existing) {
          merged[sKey] = { ...snap, feedback: snapFeedback };
          continue;
        }
        const prevFeedback = (existing.feedback || []).filter(
          (feedback) => !isSubagentStartupFeedback(feedback),
        );
        const snapIds = new Set(snapFeedback.map(subagentFeedbackKey));
        const existingFeedback = new Map<string, SubagentMessage>(
          prevFeedback.map((feedback) => [subagentFeedbackKey(feedback), feedback]),
        );
        const snapshotFeedback = snapFeedback.map((feedback) => ({
          ...existingFeedback.get(subagentFeedbackKey(feedback)),
          ...feedback,
        }));
        const wsOnly = prevFeedback.filter(
          (feedback) => !snapIds.has(subagentFeedbackKey(feedback))
        );
        merged[sKey] = {
          ...snap,
          feedback: [...snapshotFeedback, ...wsOnly],
          pending_approvals: existing.pending_approvals?.length ? existing.pending_approvals : snap.pending_approvals,
        };
      }
      for (const sKey of Object.keys(prev)) {
        if (!(sKey in incoming)) {
          delete merged[sKey];
        }
      }
      return { ...prevMap, [sid]: merged };
    };
    setSubagentSessionsMap(merge(sessionsRef.current));
    const sessions = sessionsRef.current[sid] || {};
    publishTarget({ scope: targetRef.current.scope, status: "ready", sessions, error: null,
      confirmedRunningIds: new Set(Object.values(sessions).filter(isInteractiveSubagent).map((item) => item.session_id)),
      confirmedUnavailableIds: new Set(Object.values(sessions).filter((item) => !isInteractiveSubagent(item)).map((item) => item.session_id)),
    });
    return true;
  }, [setSubagentSessionsMap, publishTarget]);

  const handleMessage = useCallback((msg: WSMessage, currentSessionId: string) => {
    if (msg.type !== "subagent_update") return;
    const raw = msg.result ?? "";
    try {
      const data = JSON.parse(raw);
      const subId = data.session_id || "";
      const parentId = msg.session_id || currentSessionId;
      if (parentId !== targetRef.current.scope.sessionId) return;
      const rawFeedback = Array.isArray(data.feedback) ? data.feedback : [];
      for (const feedback of rawFeedback) requireToolResultErrorFlag(feedback);
      for (const item of rawFeedback) {
        if (item.role === "countdown") {
          const v = parseInt(item.content, 10);
          if (!isNaN(v)) {
            setSubagentIdleCountdown(v);
          }
          break;
        }
      }
      revisionRef.current += 1;
      const runningIds = new Set(targetRef.current.confirmedRunningIds);
      const unavailableIds = new Set(targetRef.current.confirmedUnavailableIds);
      if (data._removed || data.status === "completed" || data.status === "terminated" || data.interactive === false) {
        runningIds.delete(subId);
        unavailableIds.add(subId);
      } else if (data.status === "running" && data.interactive === true) {
        runningIds.add(subId);
        unavailableIds.delete(subId);
      }
      const merge = (prevMap: Record<string, Record<string, SubagentSession>>) => {
        const prev = prevMap[parentId] || {};
        if (data._removed) {
          const next = { ...prev };
          delete next[subId];
          const nextMap = { ...prevMap, [parentId]: next };
          if (Object.keys(next).length === 0 && parentId === currentSessionId) {
            setSubagentIdleCountdown(null);
          }
          return nextMap;
        }
        const existing = prev[subId];
        const prevFeedback = (existing?.feedback || []).filter(
          (feedback) => !isSubagentStartupFeedback(feedback),
        );
        const prevApprovals = existing?.pending_approvals || [];
        const mergedFeedback = [...prevFeedback];
        const toolFeedbackIndexes = new Map<string, number>();
        prevFeedback.forEach((feedback, index) => {
          if ((feedback.role === "tool_call" || feedback.role === "tool_result") && feedback.tool_call_id) {
            toolFeedbackIndexes.set(subagentFeedbackKey(feedback), index);
          }
        });
        for (const item of rawFeedback) {
          if (item.role === "countdown") continue;
          if (isSubagentStartupFeedback(item)) continue;
          if (item.role === "status" && !item.content) continue;
          if ((item.role === "tool_call" || item.role === "tool_result") && item.tool_call_id) {
            const key = subagentFeedbackKey(item);
            const existingIndex = toolFeedbackIndexes.get(key);
            if (existingIndex !== undefined) {
              mergedFeedback[existingIndex] = { ...mergedFeedback[existingIndex], ...item };
              continue;
            }
            toolFeedbackIndexes.set(key, mergedFeedback.length);
          }
          mergedFeedback.push(item);
        }
        const newApprovals = Array.isArray(data.pending_approvals) ? data.pending_approvals : [];
        return {
          ...prevMap,
          [parentId]: {
            ...prev,
            [subId]: {
              session_id: subId,
              name: data.name || existing?.name || "",
              status: data.status || existing?.status || "running",
              feedback: mergedFeedback,
              pending_approvals: data.pending_approvals !== undefined ? newApprovals : prevApprovals,
              interactive: data.interactive !== undefined ? data.interactive : (existing?.interactive ?? true),
            },
          },
        };
      };
      setSubagentSessionsMap(merge(sessionsRef.current));
      publishTarget({ ...targetRef.current, confirmedRunningIds: runningIds, confirmedUnavailableIds: unavailableIds });
    } catch {
      console.error("Invalid subagent update payload");
    }
  }, [setSubagentSessionsMap, publishTarget]);

  return {
    subagentSessionsMap,
    setSubagentSessionsMap,
    subagentIdleCountdown,
    setSubagentIdleCountdown,
    handleMessage,
    mergeSnapshot,
    targetSnapshot, beginTargetScope, beginSnapshot, failSnapshot, readTargetSnapshot,
  };
}
