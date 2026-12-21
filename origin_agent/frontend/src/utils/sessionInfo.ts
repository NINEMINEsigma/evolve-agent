import type { SessionInfo } from "../types";
import { COLLOQUY_SID } from "../constants/session";
import labels from "../services/httpErrorLabels.json";

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

/** 严格解码会话记录：拒绝已退役的 loop_type/agents 字段，要求显式锁定字段与工具集列表。 */
export function decodeSessionInfo(value: unknown): SessionInfo {
  if (!isRecord(value)) throw new Error(labels.invalidResponse);
  if ("loop_type" in value || "agents" in value) throw new Error(labels.invalidResponse);
  if (typeof value.id !== "string" || value.id.length === 0
    || typeof value.status !== "string" || value.status.length === 0
    || typeof value.created_at !== "number" || !Number.isFinite(value.created_at)
    || !isStringArray(value.continuations)
    || typeof value.fixed_builtin !== "boolean"
    || typeof value.loaded_toolsets_locked !== "boolean"
    || !isStringArray(value.loaded_toolsets)) {
    throw new Error(labels.invalidResponse);
  }
  if (value.parents !== undefined && !isStringArray(value.parents)) throw new Error(labels.invalidResponse);
  if (value.parent !== undefined && value.parent !== null && typeof value.parent !== "string") {
    throw new Error(labels.invalidResponse);
  }
  if (value.tags !== undefined && !isStringArray(value.tags)) throw new Error(labels.invalidResponse);
  if (value.pinned !== undefined && typeof value.pinned !== "boolean") throw new Error(labels.invalidResponse);
  if (value.title !== undefined && typeof value.title !== "string") throw new Error(labels.invalidResponse);
  if (value.last_activity_at !== undefined
    && (typeof value.last_activity_at !== "number" || !Number.isFinite(value.last_activity_at))) {
    throw new Error(labels.invalidResponse);
  }
  return value as unknown as SessionInfo;
}

export function decodeSessionInfoList(value: unknown): SessionInfo[] {
  if (!Array.isArray(value)) throw new Error(labels.invalidResponse);
  return value.map(decodeSessionInfo);
}

/** 固定内置会话 ID 仅用于导航定位；保护策略必须读取会话的 fixed_builtin 字段。 */
export function fixedBuiltinSessionId(sessions: readonly SessionInfo[]): string {
  return sessions.find((item) => item.fixed_builtin)?.id ?? COLLOQUY_SID;
}
