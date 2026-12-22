import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ConfirmationDialog from "../../components/primitives/ConfirmationDialog";
import { TIMING } from "../../constants/timing";
import { AgentspaceApiError, readFile, writeFile } from "../../services/agentspaceApi";
import { fetchJsonWithTimeout } from "../../services/fetchJsonWithTimeout";
import { HttpResponseError, isPreExecutionRejection } from "../../services/httpErrors";
import type { FileSnapshot } from "../../types";
import type { JsonObject, JsonValue } from "../../types/jsonValue";
import { isJsonObject } from "../../utils/jsonValue";
import labels from "./mcpConfigLabels.json";
import "../../styles/mcp-config.css";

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

export default function McpConfigTab({ active }: { active: boolean }) {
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
  const servers = parsed && "config" in parsed ? Object.entries(parsed.config) : [];
  const parseError = parsed && "error" in parsed ? parsed.error : null;
  const status = phase === "write" ? labels.saving : phase === "read" ? labels.loading : saved ? labels.saved : "";
  const banner = error ?? (!editing ? parseError : null);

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

  return (
    <section className="mcp-config-tab" aria-label={labels.title}>
      {active && dirty && discardAction && phase === null && <ConfirmationDialog
        title={labels.title} message={labels.discard} cancelLabel={labels.keepEditing}
        confirmLabel={discardAction === "reload" ? labels.discardAndReload : labels.discardAction}
        onCancel={() => setDiscardAction(null)} onConfirm={() => {
          setDiscardAction(null);
          if (discardAction === "reload") void load();
          else discardDraft();
        }} />}
      <header className="mcp-config-heading">
        <h2>{labels.title}</h2>
        <div className="mcp-config-actions">
          <button type="button" className="modal-btn modal-btn--secondary" disabled={phase !== null}
            onClick={() => requestDiscard("reload")}>{labels.reload}</button>
          {!editing && <button type="button" className="modal-btn modal-btn--primary"
            disabled={!baseline || phase !== null} onClick={() => { setSaved(false); setEditing(true); }}>{labels.edit}</button>}
        </div>
      </header>
      <div className="mcp-config-body" data-mcp-config-ready={baseline ? "true" : undefined} aria-busy={phase !== null}>
        {banner && <p className="mcp-config-message mcp-config-message--error" role="alert">{banner}</p>}
        {status && <p className="mcp-config-status" role="status">{status}</p>}
        {editing ? (
          <div className="mcp-config-edit">
            <textarea className="llm-profile-input mcp-config-editor" aria-label={labels.content} value={draft}
              spellCheck={false} autoComplete="off" autoCapitalize="off" readOnly={phase !== null}
              onChange={(event) => { setDraft(event.target.value); if (!mustReload) setError(null); }} />
            <div className="mcp-config-actions mcp-config-edit-actions">
              <button type="button" className="modal-btn modal-btn--secondary" onClick={() => requestDiscard("cancel")} disabled={phase !== null}>{labels.cancel}</button>
              <button type="button" className="modal-btn modal-btn--primary" onClick={save}
                disabled={!baseline || mustReload || phase !== null || (!dirty && baseline.version !== null)}>{labels.save}</button>
            </div>
          </div>
        ) : servers.length > 0 ? (
          <ul className="mcp-config-servers" aria-label={labels.servers}>
            {servers.map(([name, server]) => {
              const state = serverState(name, server);
              const transport = serverTransport(server);
              return (
                <li key={name} className="mcp-config-server">
                  <strong>{name.trim() ? name : labels.unnamed}</strong>
                  <div className="mcp-config-server-meta">
                    {transport && <span className="mcp-config-transport">{transport}</span>}
                    <span className="mcp-config-badge" data-state={state}>{labels[state]}</span>
                  </div>
                </li>
              );
            })}
          </ul>
        ) : baseline && !banner && (
          <p className="mcp-config-message">{baseline.version === null ? labels.missing : labels.empty}</p>
        )}
      </div>
    </section>
  );
}
