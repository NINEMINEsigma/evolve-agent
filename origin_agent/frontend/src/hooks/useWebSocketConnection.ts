import { useCallback, useRef, useState } from "react";
import type { ClientDiagnostic, WSMessage } from "../types";
import { generateUUID } from "../utils";
import { STORAGE_KEYS } from "../constants/storage";
import { WS_CLOSE_SESSION_DELETED, WS_IN, WS_OUT } from "../constants/ws";
import { TIMING } from "../constants/timing";
import { RequestTimeoutError } from "../services/fetchWithTimeout";
import { fetchJsonWithTimeout } from "../services/fetchJsonWithTimeout";
import { decodeWSMessage } from "./wsMessageDecoder";

export interface WebSocketConnectionHandlers {
  onOpen?: (resumeSid: string | null) => void;
  /** 接收已解码的 WSMessage（判别联合），非法 JSON/流式/未知类型在解码层丢弃。 */
  onMessage?: (msg: WSMessage) => void;
  onClose?: () => void;
  onSessionDeleted?: () => void;
  onTransportDiagnostic?: (diagnostic: ClientDiagnostic) => void;
}

export interface WebSocketConnection {
  wsRef: React.RefObject<WebSocket | null>;
  status: string;
  connected: boolean;
  setStatus: React.Dispatch<React.SetStateAction<string>>;
  connect: (resumeSid?: string) => Promise<void>;
  send: (payload: unknown) => boolean;
  disconnect: () => void;
  setHandlers: (handlers: WebSocketConnectionHandlers) => void;
  manualRef: React.RefObject<boolean>;
  reconnectRef: React.RefObject<number>;
  timerRef: React.RefObject<ReturnType<typeof setTimeout> | undefined>;
  keepaliveRef: React.RefObject<ReturnType<typeof setInterval> | undefined>;
  lastRecvAtRef: React.RefObject<number>;
  lastPongAtRef: React.RefObject<number>;
  recvTick: number;
  sessionLocked: boolean;
  retryConnect: () => void;
  setResumeSessionId: (socket: WebSocket, sessionId: string) => void;
}

function decodeConnectionStatus(value: unknown, sessionId: string): { exists: boolean; occupied: boolean } {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid session status response");
  const data = value as Record<string, unknown>;
  if (data.session_id !== sessionId || typeof data.exists !== "boolean" || typeof data.occupied !== "boolean") {
    throw new Error("Invalid session status response");
  }
  return { exists: data.exists, occupied: data.occupied };
}

export function useWebSocketConnection(): WebSocketConnection {
  const [status, setStatus] = useState("connecting...");
  const [connected, setConnected] = useState(false);
  const [recvTick, setRecvTick] = useState(0);
  const [sessionLocked, setSessionLocked] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectRef = useRef(0);
  const timerRef = useRef<ReturnType<typeof setTimeout>>();
  const keepaliveRef = useRef<ReturnType<typeof setInterval>>();
  const manualRef = useRef(false);
  const lastRecvAtRef = useRef<number>(Date.now());
  const lastPongAtRef = useRef<number>(Date.now());
  const handlersRef = useRef<WebSocketConnectionHandlers>({});
  const wasOpenRef = useRef(false);
  const lastSidRef = useRef<string | undefined>(undefined);
  const connectIdRef = useRef(0);
  const statusRequestAbortRef = useRef<AbortController | null>(null);

  const setHandlers = useCallback((handlers: WebSocketConnectionHandlers) => {
    handlersRef.current = handlers;
  }, []);

  const setResumeSessionId = useCallback((socket: WebSocket, sessionId: string): void => {
    if (wsRef.current !== socket || socket.readyState !== WebSocket.OPEN || !sessionId) return;
    lastSidRef.current = sessionId;
  }, []);

  const send = useCallback((payload: unknown): boolean => {
    const socket = wsRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) return false;
    socket.send(JSON.stringify(payload));
    return true;
  }, []);

  const getOrCreateConnToken = useCallback((): string => {
    let token = sessionStorage.getItem(STORAGE_KEYS.CONN_TOKEN);
    if (!token) {
      token = generateUUID();
      sessionStorage.setItem(STORAGE_KEYS.CONN_TOKEN, token);
    }
    return token;
  }, []);

  const disconnect = useCallback(() => {
    manualRef.current = true;
    setConnected(false);
    connectIdRef.current += 1; // Invalidate in-flight async connect pre-check
    statusRequestAbortRef.current?.abort();
    statusRequestAbortRef.current = null;
    if (keepaliveRef.current) clearInterval(keepaliveRef.current);
    if (wsRef.current) {
      wsRef.current.onclose = null;
      wsRef.current.close();
      wsRef.current = null;
    }
    clearTimeout(timerRef.current);
  }, []);

  const connect = useCallback(async (resumeSid?: string) => {
    const myId = ++connectIdRef.current;
    statusRequestAbortRef.current?.abort();
    statusRequestAbortRef.current = null;
    const urlSid = new URLSearchParams(window.location.search).get("session") ?? undefined;
    // lastSid 是最终用于连接的 sid，按优先级：显式传入 > URL 参数 > localStorage 残留
    const lastSid = (resumeSid || undefined) ?? urlSid ?? localStorage.getItem(STORAGE_KEYS.SESSION_ID) ?? "";
    // preCheckSid 只覆盖用户显式指定的目标；localStorage 残留由握手失败后的状态查询确认。
    const preCheckSid = (resumeSid || undefined) ?? urlSid;
    const token = getOrCreateConnToken();

    const notifySessionDeleted = () => {
      if (myId !== connectIdRef.current) return;
      manualRef.current = true;
      reconnectRef.current = 0;
      clearTimeout(timerRef.current);
      setSessionLocked(false);
      setConnected(false);
      setStatus("会话已删除");
      handlersRef.current.onSessionDeleted?.();
    };

    // Pre-check: only when user explicitly targets an existing session
    if (preCheckSid) {
      const statusController = new AbortController();
      statusRequestAbortRef.current = statusController;
      try {
        const resp = await fetchJsonWithTimeout(
          `/api/sessions/${encodeURIComponent(preCheckSid)}/status?conn_token=${encodeURIComponent(token)}&include_visual_resources=false`,
          { signal: statusController.signal },
          {
            timeoutMs: TIMING.CRITICAL_REQUEST_TIMEOUT,
            phase: "session_status_precheck",
          },
          (value) => decodeConnectionStatus(value, preCheckSid),
        );
        if (myId !== connectIdRef.current) return; // Stale request
        if (resp.exists === false) {
          notifySessionDeleted();
          return;
        }
        if (resp.occupied) {
          setSessionLocked(true);
          setStatus("会话已被占用");
          lastSidRef.current = preCheckSid;
          return;
        }
      } catch (error) {
        if (error instanceof RequestTimeoutError && myId === connectIdRef.current) {
          handlersRef.current.onTransportDiagnostic?.({
            kind: "critical_request_timeout",
            phase: "session_status_precheck",
            duration_ms: Math.max(0, Math.round(error.elapsedMs)),
            websocket_state: "NOT_CREATED",
          });
        }
        // Pre-check failed or timed out → continue to connect.
      } finally {
        if (statusRequestAbortRef.current === statusController) {
          statusRequestAbortRef.current = null;
        }
      }
    }

    if (myId !== connectIdRef.current) return; // Stale request
    setSessionLocked(false);
    setConnected(false);
    wasOpenRef.current = false;
    lastSidRef.current = lastSid || undefined;  // Full sid (incl. localStorage fallback) for handshake rejection detection

    const qs = lastSid
      ? `?resume=${encodeURIComponent(lastSid)}&conn_token=${encodeURIComponent(token)}`
      : `?conn_token=${encodeURIComponent(token)}`;
    const ws = new WebSocket(`ws://${location.host}/ws/chat${qs}`);
    wsRef.current = ws;
    const ownsSocket = () => myId === connectIdRef.current && wsRef.current === ws;

    ws.onopen = () => {
      if (!ownsSocket()) return;
      wasOpenRef.current = true;
      reconnectRef.current = 0;
      manualRef.current = false;
      setConnected(true);
      setStatus("已连接");
      if (keepaliveRef.current) clearInterval(keepaliveRef.current);
      keepaliveRef.current = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: WS_OUT.PING }));
        }
      }, TIMING.WS_KEEPALIVE);
      handlersRef.current.onOpen?.(lastSid || null);
    };

    ws.onclose = (event) => {
      if (!ownsSocket()) return;
      setConnected(false);
      if (keepaliveRef.current) clearInterval(keepaliveRef.current);

      if (event.code === WS_CLOSE_SESSION_DELETED) {
        notifySessionDeleted();
        return;
      }

      // Handshake rejection detection: onopen never fired. Browsers may report
      // a pre-accept rejection as 1006, so the HTTP status response is authoritative.
      if (!wasOpenRef.current && lastSidRef.current) {
        const sid = lastSidRef.current;
        const statusController = new AbortController();
        statusRequestAbortRef.current?.abort();
        statusRequestAbortRef.current = statusController;
        fetchJsonWithTimeout(
          `/api/sessions/${encodeURIComponent(sid)}/status?conn_token=${encodeURIComponent(token)}&include_visual_resources=false`,
          { signal: statusController.signal },
          {
            timeoutMs: TIMING.CRITICAL_REQUEST_TIMEOUT,
            phase: "session_status_recheck",
          },
          (value) => decodeConnectionStatus(value, sid),
        )
          .then((data) => {
            if (myId !== connectIdRef.current) return;
            if (data.exists === false) {
              notifySessionDeleted();
            } else if (data.occupied) {
              setSessionLocked(true);
              setStatus("会话已被占用");
            } else {
              setStatus("连接失败");
            }
          })
          .catch((error) => {
            if (myId !== connectIdRef.current) return;
            if (error instanceof RequestTimeoutError) {
              handlersRef.current.onTransportDiagnostic?.({
                kind: "critical_request_timeout",
                phase: "session_status_recheck",
                duration_ms: Math.max(0, Math.round(error.elapsedMs)),
                websocket_state: "CLOSED",
              });
              setStatus("连接诊断超时");
            } else {
              setStatus("连接失败");
            }
          })
          .finally(() => {
            if (statusRequestAbortRef.current === statusController) {
              statusRequestAbortRef.current = null;
            }
          });
        return; // Don't trigger onClose handler or auto-reconnect
      }

      setStatus("已断开");
      handlersRef.current.onClose?.();
      if (manualRef.current) return;
      if (reconnectRef.current >= TIMING.WS_MAX_RECONNECT_TRIES) {
        setStatus("连接失败 — 已达到最大重试次数");
        return;
      }
      const delay = Math.min(TIMING.WS_RECONNECT_BASE * Math.pow(2, reconnectRef.current), TIMING.WS_MAX_RECONNECT_DELAY);
      reconnectRef.current += 1;
      setStatus(`重连中 (${(delay / 1000).toFixed(0)}s)...`);
      timerRef.current = setTimeout(() => {
        if (ownsSocket() && !manualRef.current) void connect(lastSidRef.current);
      }, delay);
    };

    ws.onmessage = (e) => {
      if (!ownsSocket()) return;
      const raw = typeof e.data === "string" ? e.data : "";
      const msg = decodeWSMessage(raw);
      if (msg === null) return;
      const now = Date.now();
      lastRecvAtRef.current = now;
      setRecvTick((v) => v + 1);
      const payloadLen = raw.length;
      // 日志只输出已验证且已知的消息 type
      console.debug(`[ws recv] type=${msg.type} len=${payloadLen} at=${now}`);
      if (msg.type === WS_IN.PONG) {
        lastPongAtRef.current = now;
      }
      handlersRef.current.onMessage?.(msg);
    };
  }, [getOrCreateConnToken]);

  const retryConnect = useCallback(() => {
    setSessionLocked(false);
    connect(lastSidRef.current);
  }, [connect]);

  return {
    wsRef,
    status,
    connected,
    setStatus,
    connect,
    send,
    disconnect,
    setHandlers,
    manualRef,
    reconnectRef,
    timerRef,
    keepaliveRef,
    lastRecvAtRef,
    lastPongAtRef,
    recvTick,
    sessionLocked,
    retryConnect,
    setResumeSessionId,
  };
}
