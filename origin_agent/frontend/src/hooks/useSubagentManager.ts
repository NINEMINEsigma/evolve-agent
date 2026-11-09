import { useCallback, useState } from "react";
import { SubagentMessage, SubagentSession, WSMessage } from "../types";
import { CONTENT_PREVIEW_LEN } from "../constants/session";
import { contentToText } from "../features/chat/messageCollapse";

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
  mergeSnapshot: (sid: string, data: { subagents?: Record<string, SubagentSession> }) => void;
}

export function useSubagentManager(): SubagentManager {
  const [subagentSessionsMap, setSubagentSessionsMap] = useState<Record<string, Record<string, SubagentSession>>>({});
  const [subagentIdleCountdown, setSubagentIdleCountdown] = useState<number | null>(null);

  const mergeSnapshot = useCallback((sid: string, data: { subagents?: Record<string, SubagentSession> }) => {
    if (!data.subagents) return;
    for (const session of Object.values(data.subagents)) {
      for (const feedback of session.feedback || []) requireToolResultErrorFlag(feedback);
    }
    setSubagentSessionsMap((prevMap) => {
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
    });
  }, []);

  const handleMessage = useCallback((msg: WSMessage, currentSessionId: string) => {
    if (msg.type !== "subagent_update") return;
    const raw = msg.result ?? "";
    try {
      const data = JSON.parse(raw);
      const subId = data.session_id || "";
      const parentId = msg.session_id || currentSessionId;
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
      setSubagentSessionsMap((prevMap) => {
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
      });
    } catch {
      console.error("Invalid subagent update payload");
    }
  }, []);

  return {
    subagentSessionsMap,
    setSubagentSessionsMap,
    subagentIdleCountdown,
    setSubagentIdleCountdown,
    handleMessage,
    mergeSnapshot,
  };
}
