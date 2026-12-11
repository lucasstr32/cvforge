import { deleteMessage } from "../lib/candidates";
import { DialogButtons } from "./DialogButtons";
import { Modal } from "./Modal";
import { MessageLine } from "./ui/Field";

type DeleteDialogProps = {
  /** What will be deleted, by name: "Delete Data Engineer?". */
  title: string;
  /** What goes with it, and how many. */
  details: string;
  busy: boolean;
  /** The code of a failed deletion. */
  error: string | undefined;
  onConfirm: () => void;
  onCancel: () => void;
};

/** The confirmation before a deletion. All state lives in the panel that opens it. */
export function DeleteDialog(props: DeleteDialogProps) {
  const { title, details, busy, error } = props;
  return (
    <Modal labelledBy="delete-title" onClose={props.onCancel}>
      <h2 id="delete-title">{title}</h2>
      <p>{details} This cannot be undone.</p>
      <MessageLine
        error={error !== undefined ? deleteMessage(error) : undefined}
        lines={2}
      />
      <DialogButtons
        confirmLabel="Yes, delete"
        busyLabel="Deleting…"
        danger
        busy={busy}
        onConfirm={props.onConfirm}
        onCancel={props.onCancel}
      />
    </Modal>
  );
}
