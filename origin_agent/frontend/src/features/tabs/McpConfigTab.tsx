import ConfirmationDialog from "../../components/primitives/ConfirmationDialog";
import { useTabData } from "./TabDataContext";
import labels from "./mcpConfigLabels.json";
import "../../styles/mcp-config.css";

export default function McpConfigTab({ active }: { active: boolean }) {
  const {
    hasBaseline, emptyMessage, canSave, draft, editing, dirty, phase, servers, status, banner,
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
            <textarea className="llm-profile-input mcp-config-editor" aria-label={labels.content} value={draft}
              spellCheck={false} autoComplete="off" autoCapitalize="off" readOnly={phase !== null}
              onChange={(event) => changeDraft(event.target.value)} />
            <div className="mcp-config-actions mcp-config-edit-actions">
              <button type="button" className="modal-btn modal-btn--secondary" onClick={() => requestDiscard("cancel")} disabled={phase !== null}>{labels.cancel}</button>
              <button type="button" className="modal-btn modal-btn--primary" onClick={save}
                disabled={!canSave}>{labels.save}</button>
            </div>
          </div>
        ) : servers.length > 0 ? (
          <ul className="mcp-config-servers" aria-label={labels.servers}>
            {servers.map(({ name, state, transport }) => (
              <li key={name} className="mcp-config-server">
                <strong>{name.trim() ? name : labels.unnamed}</strong>
                <div className="mcp-config-server-meta">
                  {transport && <span className="mcp-config-transport">{transport}</span>}
                  <span className="mcp-config-badge" data-state={state}>{labels[state]}</span>
                </div>
              </li>
            ))}
          </ul>
        ) : hasBaseline && !banner && (
          <p className="mcp-config-message">{emptyMessage}</p>
        )}
      </div>
    </section>
  );
}
