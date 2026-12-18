import { useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";

interface ProjectDialogProps {
  title: string;
  children: ReactNode;
  actions: ReactNode;
  onClose(): void;
  describeBody?: boolean;
}

export default function ProjectDialog({ title, children, actions, onClose, describeBody }: ProjectDialogProps) {
  const id = useId();
  const dialog = useRef<HTMLDialogElement>(null);

  useLayoutEffect(() => {
    const element = dialog.current;
    if (!element) return;
    element.showModal();
    element.querySelector<HTMLButtonElement>("[data-dialog-initial-focus]")?.focus();
    return () => { element.close(); };
  }, []);

  return createPortal(
    <dialog ref={dialog} className="modal-window project-dialog" aria-labelledby={`${id}-title`}
      aria-describedby={describeBody ? `${id}-body` : undefined}
      onCancel={(event) => { event.preventDefault(); onClose(); }}>
      <div className="modal-title" id={`${id}-title`}>{title}</div>
      <div className="modal-body" id={`${id}-body`}>{children}</div>
      <div className="modal-actions">{actions}</div>
    </dialog>, document.body,
  );
}
