import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { HttpResponseError, isPreExecutionRejection } from "../../services/httpErrors";
import { readSessionContextLimit, updateSessionContextLimit } from "./api";
import { sessionContextLimitLabels as labels } from "./labels";
import type {
  ContextLimitReadStatus, ContextLimitSaveOutcome, SessionContextLimitOptions,
  SessionContextLimitState, UseSessionContextLimitState,
} from "./types";

interface EditorState {
  sessionId: string;
  state: SessionContextLimitState | null;
  readStatus: ContextLimitReadStatus;
  saveOutcome: ContextLimitSaveOutcome;
  error: string | null;
}

interface SettingsRequest {
  sessionId: string;
  generation: number;
  kind: "read" | "write";
  controller: AbortController;
}

function empty(sessionId: string): EditorState {
  return { sessionId, state: null, readStatus: "idle", saveOutcome: "idle", error: null };
}

function message(cause: unknown): string {
  return cause instanceof Error ? cause.message : labels.requestError;
}

function writeRejected(cause: unknown): boolean {
  if (!(cause instanceof HttpResponseError)) return false;
  return isPreExecutionRejection(cause)
    || (cause.status === 409 && cause.code === "context_limit_revision_conflict")
    || (cause.status === 403 && (cause.code === "session_archived" || cause.code === "colloquy_operation_forbidden"))
    || (cause.status === 404 && cause.code === "session_not_found");
}

export function useSessionContextLimit(options: SessionContextLimitOptions): UseSessionContextLimitState {
  const { sessionId, ready, menuOpen } = options;
  const [editor, setEditor] = useState<EditorState>(() => empty(sessionId));
  const editorRef = useRef(editor);
  const optionsRef = useRef(options);
  optionsRef.current = options;
  const mountedRef = useRef(false);
  const generationRef = useRef(0);
  const requestRef = useRef<SettingsRequest | null>(null);
  const pendingActivationRead = useRef(false);
  const activationRef = useRef({ sessionId: "", ready: false, menuOpen: false });

  const publish = useCallback((next: EditorState) => {
    editorRef.current = next;
    if (mountedRef.current) setEditor(next);
  }, []);

  const owns = useCallback((request: SettingsRequest): boolean => (
    mountedRef.current && requestRef.current === request
    && generationRef.current === request.generation
    && optionsRef.current.sessionId === request.sessionId
  ), []);

  const refresh = useCallback(async (): Promise<boolean> => {
    const scope = optionsRef.current;
    if (!mountedRef.current || !scope.ready || !scope.sessionId || requestRef.current !== null
      || editorRef.current.sessionId !== scope.sessionId) return false;
    const request: SettingsRequest = {
      sessionId: scope.sessionId, generation: ++generationRef.current,
      kind: "read", controller: new AbortController(),
    };
    requestRef.current = request;
    publish({ ...editorRef.current, readStatus: "loading", error: null });
    try {
      const state = await readSessionContextLimit(request.sessionId, request.controller.signal);
      if (!owns(request)) return false;
      publish({ sessionId: request.sessionId, state, readStatus: "ready", saveOutcome: "idle", error: null });
      return true;
    } catch (cause) {
      if (!owns(request)) return false;
      publish({
        ...editorRef.current, readStatus: "error",
        error: editorRef.current.saveOutcome === "uncertain" ? `${labels.unknownSave} ${message(cause)}` : message(cause),
      });
      return false;
    } finally {
      if (owns(request)) requestRef.current = null;
    }
  }, [owns, publish]);

  const toggle = useCallback(async (): Promise<boolean> => {
    const scope = optionsRef.current;
    const current = editorRef.current;
    const baseline = current.state;
    if (!mountedRef.current || !scope.ready || !scope.sessionId || scope.archived
      || current.sessionId !== scope.sessionId || !baseline?.editable
      || current.readStatus !== "ready" || current.saveOutcome !== "idle"
      || requestRef.current !== null) return false;
    const mode = baseline.mode === "rotate" ? "compress" : "rotate";
    const request: SettingsRequest = {
      sessionId: scope.sessionId, generation: ++generationRef.current,
      kind: "write", controller: new AbortController(),
    };
    requestRef.current = request;
    publish({ ...current, saveOutcome: "saving", error: null });
    try {
      const state = await updateSessionContextLimit(
        request.sessionId, mode, baseline.revision, request.controller.signal,
      );
      if (!owns(request)) return false;
      publish({ sessionId: request.sessionId, state, readStatus: "ready", saveOutcome: "idle", error: null });
      return true;
    } catch (cause) {
      if (!owns(request)) return false;
      const rejected = writeRejected(cause);
      publish({
        ...editorRef.current,
        readStatus: rejected ? "error" : editorRef.current.readStatus,
        saveOutcome: rejected ? "idle" : "uncertain",
        error: rejected ? message(cause) : `${labels.unknownSave} ${message(cause)}`,
      });
      return false;
    } finally {
      if (owns(request)) {
        requestRef.current = null;
        const reread = pendingActivationRead.current && optionsRef.current.ready
          && optionsRef.current.menuOpen && editorRef.current.saveOutcome !== "uncertain";
        pendingActivationRead.current = false;
        if (reread) void refresh();
      }
    }
  }, [owns, publish, refresh]);

  const dismissError = useCallback(() => {
    if (mountedRef.current && editorRef.current.sessionId === optionsRef.current.sessionId) {
      publish({ ...editorRef.current, error: null });
    }
  }, [publish]);

  useLayoutEffect(() => {
    mountedRef.current = true;
    publish(editorRef.current.sessionId === sessionId ? editorRef.current : empty(sessionId));
    return () => {
      mountedRef.current = false;
      generationRef.current++;
      const request = requestRef.current;
      requestRef.current = null;
      pendingActivationRead.current = false;
      activationRef.current = { sessionId: "", ready: false, menuOpen: false };
      request?.controller.abort();
      const previous = editorRef.current;
      editorRef.current = {
        ...previous,
        readStatus: previous.readStatus === "loading" ? (previous.state ? "ready" : "idle") : previous.readStatus,
        saveOutcome: request?.kind === "write" ? "uncertain" : previous.saveOutcome,
        error: request?.kind === "write" ? labels.unknownSave : previous.error,
      };
    };
  }, [sessionId, publish]);

  useEffect(() => {
    const previous = activationRef.current;
    activationRef.current = { sessionId, ready, menuOpen };
    const activated = previous.sessionId !== sessionId || (ready && !previous.ready) || (menuOpen && !previous.menuOpen);
    if (!ready || !sessionId || !activated || editorRef.current.saveOutcome === "uncertain") return;
    if (requestRef.current?.kind === "write") pendingActivationRead.current = true;
    else if (requestRef.current === null) void refresh();
  }, [sessionId, ready, menuOpen, refresh]);

  const current = editor.sessionId === sessionId ? editor : empty(sessionId);
  const loading = current.readStatus === "loading";
  const saving = current.saveOutcome === "saving";
  return {
    state: current.state, loading, readFailed: current.readStatus === "error",
    saving, uncertain: current.saveOutcome === "uncertain", error: current.error,
    canToggle: ready && !options.archived && current.state?.editable === true
      && current.readStatus === "ready" && current.saveOutcome === "idle" && !loading,
    canRefresh: ready && !!sessionId && !loading && !saving,
    toggle, refresh, dismissError,
  };
}
