import { useEffect, useId, useRef } from "react";
import type { ReactElement } from "react";
import { createPortal } from "react-dom";
import ModalWindow from "../../components/primitives/ModalWindow";
import { formatMediaLabel, mediaInputLabels as labels } from "./labels";
import MediaPreview from "./MediaPreview";
import { MEDIA_POLICIES, type MediaDetailsWindowProps } from "./types";

export default function MediaDetailsWindow({
  item, sessionId, disabled, pending, error, onSetPolicy, onClose,
}: MediaDetailsWindowProps): ReactElement {
  const policyLabelId = useId();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const closeButton = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    closeButton.current?.focus({ preventScroll: true });
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Tab") return;
      const container = containerRef.current;
      if (container === null) return;
      const fullscreen = document.fullscreenElement;
      const focusScope = fullscreen && container.contains(fullscreen) ? fullscreen : container;
      const controls = Array.from(focusScope.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), summary, a[href], [tabindex]:not([tabindex="-1"])',
      )).filter((element) => element.tabIndex >= 0 && element.getClientRects().length > 0);
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (!first || !last) return;
      if (!focusScope.contains(document.activeElement)
        || (event.shiftKey && document.activeElement === first)
        || (!event.shiftKey && document.activeElement === last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [sessionId, item.media_id]);

  const actions = <button ref={closeButton} type="button" className="modal-btn modal-btn--secondary"
    onClick={onClose}>{labels.close}</button>;
  const dismiss = () => {
    if (!containerRef.current?.contains(document.fullscreenElement)) onClose();
  };
  return createPortal(<div ref={containerRef} className="session-media-modal-root">
    <ModalWindow title={labels.detailsTitle} actions={actions} onClose={dismiss}
      closeOnOverlayClick closeOnEsc className="session-media-details-window">
      <div className="session-media-details-layout">
        <section className="session-media-details-preview">
          <MediaPreview key={`${sessionId}:${item.media_id}`} item={item} sessionId={sessionId} variant="detail" />
        </section>
        <section className="session-media-details-info">
          <div className="session-media-settings">
            <div className="session-media-policy-label" id={policyLabelId}>
              <span className="session-media-label-hint"
                data-tooltip={[labels.sendDescription, labels.forwardingNote, labels.timingNote].join("\n")}>
                {labels.sendLabel}
              </span>
            </div>
            <div className="session-media-policy-options" role="group" aria-labelledby={policyLabelId} aria-busy={pending}>
              {MEDIA_POLICIES.map((policy) => <button key={policy} type="button" className="session-media-control"
                aria-pressed={item.media_policy === policy} disabled={disabled} aria-disabled={pending || undefined}
                onClick={() => {
                  if (!pending && !disabled && item.media_policy !== policy) onSetPolicy(policy);
                }}>{labels.policies[policy]}</button>)}
            </div>
            <div className="session-media-setting-state" role="status">
              {pending ? labels.saving : labels.policies[item.media_policy]}
            </div>
          </div>
          {disabled && <p className="session-media-warning" role="status">{labels.settingsDisabled}</p>}
          {error && <div className="session-media-warning" role="alert">
            <p>{error.startsWith(labels.unknownSave) ? labels.unknownSave : labels.saveFailed}</p>
            <details className="session-media-error-details"><summary tabIndex={0}>{labels.errorDetails}</summary><pre>{error}</pre></details>
          </div>}
          <dl className="session-media-details-fields">
            <dt>{labels.source}</dt><dd>{item.source_path ?? labels.unknownSource}</dd>
            <dt>{labels.character}</dt><dd>{item.character_name ?? labels.roles[item.role]}</dd>
            <dt>{labels.messageType}</dt><dd>{labels.roles[item.role]}</dd>
            <dt>{labels.historyLocation}</dt><dd>{formatMediaLabel(labels.historyLocationValue, {
              message: item.history_index + 1, block: item.block_index + 1,
            })}</dd>
            <dt>{labels.descriptionCache}</dt><dd>{item.has_forward_description ? labels.cached : labels.notCached}</dd>
            <dt>{labels.inlineSize}</dt><dd>{item.inline_payload_chars === null ? labels.remoteMedia
              : formatMediaLabel(labels.inlineSizeValue, { size: (item.inline_payload_chars / 1024).toFixed(1) })}</dd>
            {item.mime_type && <><dt>{labels.mimeType}</dt><dd><code>{item.mime_type}</code></dd></>}
            {item.tool_call_id && <><dt>{labels.toolCall}</dt><dd><code>{item.tool_call_id}</code></dd></>}
            <dt>{labels.identity}</dt><dd><code>{item.media_id}</code></dd>
          </dl>
        </section>
      </div>
    </ModalWindow>
  </div>, document.body);
}
