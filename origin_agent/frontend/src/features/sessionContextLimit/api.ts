import { COLLOQUY_SID } from "../../constants/session";
import { TIMING } from "../../constants/timing";
import { fetchJsonWithTimeout } from "../../services/fetchJsonWithTimeout";
import { decodeHttpError } from "../../services/httpErrors";
import { sessionContextLimitLabels as labels } from "./labels";
import type { ContextLimitMode, SessionContextLimitState } from "./types";

function endpoint(sessionId: string): string {
  return `/api/sessions/${encodeURIComponent(sessionId)}/context-limit`;
}

export function decodeSessionContextLimitState(
  value: unknown, expectedSessionId: string,
): SessionContextLimitState {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    throw new Error(labels.protocolError);
  }
  const data = value as Record<string, unknown>;
  const fields = ["session_id", "mode", "revision", "editable"];
  if (Object.keys(data).length !== fields.length || Object.keys(data).some((key) => !fields.includes(key))
    || data.session_id !== expectedSessionId || expectedSessionId.length === 0
    || (data.mode !== "rotate" && data.mode !== "compress")
    || typeof data.revision !== "number" || !Number.isSafeInteger(data.revision) || data.revision < 0
    || typeof data.editable !== "boolean") {
    throw new Error(labels.protocolError);
  }
  if (expectedSessionId === COLLOQUY_SID && (data.mode !== "compress" || data.editable || data.revision !== 0)) {
    throw new Error(labels.protocolError);
  }
  return { session_id: expectedSessionId, mode: data.mode, revision: data.revision, editable: data.editable };
}

export function readSessionContextLimit(
  sessionId: string, signal?: AbortSignal,
): Promise<SessionContextLimitState> {
  return fetchJsonWithTimeout(endpoint(sessionId), { method: "GET", signal, cache: "no-store" }, {
    timeoutMs: TIMING.CRITICAL_REQUEST_TIMEOUT,
    phase: "session-context-limit-read",
    createHttpError: decodeHttpError,
  }, (value) => decodeSessionContextLimitState(value, sessionId));
}

export async function updateSessionContextLimit(
  sessionId: string, mode: ContextLimitMode, expectedRevision: number, signal?: AbortSignal,
): Promise<SessionContextLimitState> {
  const state = await fetchJsonWithTimeout(endpoint(sessionId), {
    method: "PUT", signal, cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, expected_revision: expectedRevision }),
  }, {
    timeoutMs: TIMING.CRITICAL_REQUEST_TIMEOUT,
    phase: "session-context-limit-save",
    createHttpError: decodeHttpError,
  }, (value) => decodeSessionContextLimitState(value, sessionId));
  if (state.mode !== mode || state.revision !== expectedRevision + 1) throw new Error(labels.protocolError);
  return state;
}
