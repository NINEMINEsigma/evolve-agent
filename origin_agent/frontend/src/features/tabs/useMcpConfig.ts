import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { TIMING } from "../../constants/timing";
import { AgentspaceApiError, readFile, writeFile } from "../../services/agentspaceApi";
import { fetchJsonWithTimeout } from "../../services/fetchJsonWithTimeout";
import { HttpResponseError, isPreExecutionRejection } from "../../services/httpErrors";
import type { FileSnapshot } from "../../types";
import type { JsonObject, JsonValue } from "../../types/jsonValue";
import { isJsonObject } from "../../utils/jsonValue";
import type { TabPreviewMcpInput } from "./tabPreviewTypes";
import labels from "./mcpConfigLabels.json";

type Baseline = Pick<FileSnapshot, "path" | "content"> & { version: string | null };
type Phase = "read" | "write";

function parseConfig(text: string): { config: JsonObject } | { error: string } {
  try {
    const value: unknown = JSON.parse(text);
    return isJsonObject(value) ? { config: value } : { error: labels.invalidRoot };
  } catch {
    return { error: labels.invalidJson };
  }
}

function serverState(name: string, server: JsonValue): "enabled" | "disabled" | "invalid" {
  if (!name.trim() || !isJsonObject(server)
    || ("enabled" in server && typeof server.enabled !== "boolean")) return "invalid";
  if (server.enabled === false) return "disabled";
  if ("url" in server) {
    if (typeof server.url !== "string" || !/^https?:\/\//i.test(server.url.trim())) return "invalid";
    try {
      return new URL(server.url).hostname ? "enabled" : "invalid";
    } catch {
      return "invalid";
    }
  }
  return typeof server.command === "string" && server.command.trim() ? "enabled" : "invalid";
}

function serverTransport(server: JsonValue): string | null {
  if (!isJsonObject(server)) return null;
  if ("url" in server) {
    switch (server.transport) {
      case "sse": return "SSE";
      case undefined:
      case "http":
      case "streamable_http":
      case "streamable-http": return "HTTP";
      default: return null;
    }
  }
  return typeof server.command === "string" && server.command.trim() ? "stdio" : null;
}

function validateConfig(text: string): string | null {
  const parsed = parseConfig(text);
  if ("error" in parsed) return parsed.error;
  return Object.entries(parsed.config).some(([name, server]) => serverState(name, server) === "invalid")
    ? labels.invalidServer : null;
}

function locateConfig(signal: AbortSignal): Promise<string> {
  return fetchJsonWithTimeout("/api/mcp/config-location", { signal }, {
    timeoutMs: TIMING.CRITICAL_REQUEST_TIMEOUT, phase: "mcp-config-location",
  }, (value) => {
    if (!isJsonObject(value) || typeof value.path !== "string" || !value.path) {
      throw new Error("Invalid MCP configuration location");
    }
    return value.path;
  });
}

function verifySnapshot(path: string, snapshot: FileSnapshot): FileSnapshot {
  if (snapshot.path !== path || !/^[a-f0-9]{64}$/.test(snapshot.version)) {
    throw new Error("Invalid MCP configuration snapshot");
  }
  return snapshot;
}

/** Single configuration owner for the editor and the read-only tab preview. */
export function useMcpConfig(active: boolean) {
  const [baseline, setBaseline] = useState<Baseline | null>(null);
  const [draft, setDraft] = useState("");
  const [editing, setEditing] = useState(false);
  const [phase, setPhase] = useState<Phase | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [mustReload, setMustReload] = useState(false);
  const [discardAction, setDiscardAction] = useState<"cancel" | "reload" | null>(null);
  const operation = useRef<AbortController | null>(null);
  const opened = useRef(false);
  const dirty = baseline !== null && baseline.content !== draft;

  const run = useCallback(async (
    nextPhase: Phase,
    action: (controller: AbortController) => Promise<void>,
  ) => {
    if (operation.current !== null) return;
    const controller = new AbortController();
    operation.current = controller;
    setPhase(nextPhase);
    setError(null);
    setSaved(false);
    const timer = window.setTimeout(() => controller.abort(), TIMING.CRITICAL_REQUEST_TIMEOUT);
    try {
      await action(controller);
    } finally {
      window.clearTimeout(timer);
      if (operation.current === controller) {
        operation.current = null;
        setPhase(null);
      }
    }
  }, []);

  const load = useCallback(() => run("read", async (controller) => {
    try {
      const path = await locateConfig(controller.signal);
      let snapshot: Baseline;
      try {
        snapshot = verifySnapshot(path, await readFile(path, controller.signal));
      } catch (cause) {
        if (!(cause instanceof AgentspaceApiError && cause.status === 404 && cause.code === "not_found")) throw cause;
        snapshot = { path, content: "{}", version: null };
      }
      if (operation.current !== controller) return;
      setBaseline(snapshot);
      setDraft(snapshot.content);
      setMustReload(false);
    } catch (cause) {
      if (operation.current !== controller) return;
      setMustReload(true);
      const code = cause instanceof HttpResponseError ? cause.code : null;
      setError(code === "mcp_config_not_editable" ? labels.notEditable : labels.loadFailed);
    }
  }), [run]);

  useEffect(() => () => {
    operation.current?.abort();
    operation.current = null;
    opened.current = false;
  }, []);

  useEffect(() => {
    if (active && !opened.current) {
      opened.current = true;
      void load();
    }
  }, [active, load]);

  useEffect(() => {
    if (!dirty && phase !== "write") return;
    if (!baseline) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [baseline, dirty, phase]);

  const save = () => {
    if (!baseline || mustReload || operation.current || (!dirty && baseline.version !== null)) return;
    const validationError = validateConfig(draft);
    if (validationError) {
      setError(validationError);
      return;
    }
    void run("write", async (controller) => {
      let submitted = false;
      try {
        const currentPath = await locateConfig(controller.signal);
        if (operation.current !== controller) return;
        if (currentPath !== baseline.path) {
          setMustReload(true);
          setError(labels.conflict);
          return;
        }
        submitted = true;
        const result = verifySnapshot(currentPath, await writeFile(
          currentPath, draft, baseline.version, undefined, controller.signal,
        ));
        if (result.content !== draft) throw new Error("MCP configuration save was not confirmed");
        if (operation.current !== controller) return;
        setBaseline(result);
        setEditing(false);
        setSaved(true);
      } catch (cause) {
        if (operation.current !== controller) return;
        if (cause instanceof AgentspaceApiError && cause.status === 423) {
          setError(labels.locked);
        } else if (cause instanceof AgentspaceApiError && cause.status === 409) {
          setMustReload(true);
          setError(labels.conflict);
        } else if (!submitted || (cause instanceof AgentspaceApiError && (
          isPreExecutionRejection(cause.httpError) || (cause.status === 400 && cause.code === "invalid_path")
        ))) {
          setError(labels.saveRejected);
        } else {
          setMustReload(true);
          setError(labels.uncertain);
        }
      }
    });
  };

  const content = baseline?.content;
  const parsed = useMemo(() => content === undefined ? null : parseConfig(content), [content]);
  const servers = useMemo(() => parsed && "config" in parsed
    ? Object.entries(parsed.config).map(([name, server]) => ({
      name, state: serverState(name, server), transport: serverTransport(server),
    })) : [], [parsed]);
  const parseError = parsed && "error" in parsed ? parsed.error : null;
  const status = phase === "write" ? labels.saving : phase === "read" ? labels.loading : saved ? labels.saved : "";
  const banner = error ?? (!editing ? parseError : null);

  const snapshot = useMemo<TabPreviewMcpInput["snapshot"]>(() => {
    if (!baseline) return null;
    if (baseline.version === null) return { kind: "missing" };
    if (parseError !== null) return { kind: "invalid" };
    const counts = { enabled: 0, disabled: 0, invalid: 0 };
    for (const server of servers) counts[server.state] += 1;
    return { kind: "ready", ...counts };
  }, [baseline, parseError, servers]);
  const preview: TabPreviewMcpInput = {
    snapshot, loading: phase === "read", stale: mustReload || phase === "write",
  };

  useEffect(() => {
    if (!active) setDiscardAction(null);
  }, [active]);

  const discardDraft = () => {
    if (!baseline || operation.current) return;
    setDraft(baseline.content);
    setEditing(false);
    if (!mustReload) setError(null);
  };

  const requestDiscard = (action: "cancel" | "reload") => {
    if (operation.current) return;
    if (dirty) setDiscardAction(action);
    else if (action === "reload") void load();
    else discardDraft();
  };

  return {
    hasBaseline: baseline !== null,
    emptyMessage: baseline?.version === null ? labels.missing : labels.empty,
    canSave: baseline !== null && !mustReload && phase === null && (dirty || baseline.version === null),
    draft, editing, dirty, phase, servers, status, banner, preview, discardAction,
    requestDiscard, save,
    startEditing: () => { setSaved(false); setEditing(true); },
    changeDraft: (value: string) => { setDraft(value); if (!mustReload) setError(null); },
    cancelDiscard: () => setDiscardAction(null),
    confirmDiscard: () => {
      setDiscardAction(null);
      if (discardAction === "reload") void load();
      else discardDraft();
    },
  };
}

export type UseMcpConfigState = ReturnType<typeof useMcpConfig>;
