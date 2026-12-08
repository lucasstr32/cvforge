import { deleteMessage } from "../lib/candidates";
import { Modal } from "./Modal";
import styles from "./DeleteDialog.module.css";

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
      {error !== undefined && (
        <p role="alert" className={styles.error}>
          {deleteMessage(error)}
        </p>
      )}
      <div className={styles.actions}>
        <button type="button" onClick={props.onConfirm} disabled={busy}>
          Yes, delete
        </button>
        <button type="button" onClick={props.onCancel} disabled={busy}>
          Go back
        </button>
      </div>
    </Modal>
  );
}
