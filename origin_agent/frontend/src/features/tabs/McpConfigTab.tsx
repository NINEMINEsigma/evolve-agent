import ConfirmationDialog from "../../components/primitives/ConfirmationDialog";
import { useTabData } from "./TabDataContext";
import labels from "./mcpConfigLabels.json";
import "../../styles/mcp-config.css";

export default function McpConfigTab({ active }: { active: boolean }) {
  const {
    hasBaseline, emptyMessage, canSave, draft, editing, dirty, phase, groups, status, banner,
    discardAction, requestDiscard, save, startEditing, changeDraft, cancelDiscard, confirmDiscard,
  } = useTabData().mcp;

  return (
    <section className="mcp-config-tab" aria-label={labels.title}>
      {active && dirty && discardAction && phase === null && <ConfirmationDialog
        title={labels.title} message={labels.discard} cancelLabel={labels.keepEditing}
        confirmLabel={discardAction === "reload" ? labels.discardAndReload : labels.discardAction}
        onCancel={cancelDiscard} onConfirm={confirmDiscard} />}
      <header className="mcp-config-heading">
        <h2>{labels.title}</h2>
        <div className="mcp-config-actions">
          <button type="button" className="modal-btn modal-btn--secondary" disabled={phase !== null}
            onClick={() => requestDiscard("reload")}>{labels.reload}</button>
          {!editing && <button type="button" className="modal-btn modal-btn--primary"
            disabled={!hasBaseline || phase !== null} onClick={startEditing}>{labels.edit}</button>}
        </div>
      </header>
      <div className="mcp-config-body" data-mcp-config-ready={hasBaseline ? "true" : undefined} aria-busy={phase !== null}>
        {banner && <p className="mcp-config-message mcp-config-message--error" role="alert">{banner}</p>}
        {status && <p className="mcp-config-status" role="status">{status}</p>}
        {editing ? (
          <div className="mcp-config-edit">
            <p className="mcp-config-status">{labels.scopeHint}</p>
            <div className="mcp-config-example">
              <span>{labels.groupHint}</span>
              <code>{'{"mc": [{"agent_name":"Eve","command":"server-a"}, {"agent_name":"Fantuan","command":"server-b"}]}'}</code>
            </div>
            <textarea className="llm-profile-input mcp-config-editor" aria-label={labels.content} value={draft}
              spellCheck={false} autoComplete="off" autoCapitalize="off" readOnly={phase !== null}
              onChange={(event) => changeDraft(event.target.value)} />
            <div className="mcp-config-actions mcp-config-edit-actions">
              <button type="button" className="modal-btn modal-btn--secondary" onClick={() => requestDiscard("cancel")} disabled={phase !== null}>{labels.cancel}</button>
              <button type="button" className="modal-btn modal-btn--primary" onClick={save}
                disabled={!canSave}>{labels.save}</button>
            </div>
          </div>
        ) : groups.length > 0 ? (
          <div className="mcp-config-groups">
            {groups.map(({ agent, rows }) => {
              const scope = agent === null ? "global" : agent === undefined ? "invalid" : "agent";
              const title = agent === null ? labels.global : agent ?? labels.unassigned;
              return (
                <section key={`${scope}:${title}`} className="mcp-config-group" data-scope={scope}>
                  <h3>
                    <span className="mcp-config-scope-icon" aria-hidden="true">
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
                        {scope === "global" ? <><circle cx="12" cy="12" r="9" /><ellipse cx="12" cy="12" rx="4" ry="9" /><path d="M3 12h18" /></>
                          : scope === "agent" ? <><circle cx="12" cy="8" r="4" /><path d="M4 21v-1a8 6 0 0 1 16 0v1" /></>
                          : <><circle cx="12" cy="12" r="9" /><path d="M12 7v6m0 4v.1" /></>}
                      </svg>
                    </span>
                    <span className="mcp-config-owner">{title}</span>
                    {scope === "agent" && <span className="mcp-config-scope-label">{labels.agent}</span>}
                    <span className="mcp-config-count">{rows.length} {labels.total}</span>
                  </h3>
                  <ul className="mcp-config-servers" aria-label={`${title} · ${labels.servers}`}>
                    {rows.map(({ key, name, state, transport }) => (
                      <li key={key} className="mcp-config-server">
                        <strong>{name.trim() ? name : labels.unnamed}</strong>
                        <div className="mcp-config-server-meta">
                          {transport && <span className="mcp-config-transport">{transport}</span>}
                          <span className="mcp-config-badge" data-state={state}>{labels[state]}</span>
                        </div>
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
        ) : hasBaseline && !banner && (
          <p className="mcp-config-message">{emptyMessage}</p>
        )}
      </div>
    </section>
  );
}
