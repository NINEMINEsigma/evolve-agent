import ProjectDialog from "./ProjectDialog";

interface ConfirmationDialogProps {
  title: string;
  message: string;
  confirmLabel: string;
  cancelLabel: string;
  onConfirm(): void;
  onCancel(): void;
}

export default function ConfirmationDialog({ title, message, confirmLabel, cancelLabel, onConfirm, onCancel }: ConfirmationDialogProps) {
  return <ProjectDialog title={title} onClose={onCancel} describeBody actions={<>
    <button data-dialog-initial-focus className="modal-btn modal-btn--secondary" type="button" onClick={onCancel}>{cancelLabel}</button>
    <button className="modal-btn modal-btn--danger" type="button" onClick={onConfirm}>{confirmLabel}</button>
  </>}>{message}</ProjectDialog>;
}
