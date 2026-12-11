import buttons from "./buttons.module.css";
import styles from "./DialogButtons.module.css";

type DialogButtonsProps = {
  /** The words on the button that does it, such as "Yes, delete". */
  confirmLabel: string;
  /** The words on it while it works, such as "Deleting…". */
  busyLabel: string;
  /** A deletion looks like danger; any other change is the main action. */
  danger?: boolean;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
};

/** The buttons of every dialog, in one order: Go back, then the action, on the right. */
export function DialogButtons({
  confirmLabel,
  busyLabel,
  danger = false,
  busy,
  onConfirm,
  onCancel,
}: DialogButtonsProps) {
  return (
    <div className={styles.buttons}>
      <button type="button" onClick={onCancel} disabled={busy}>
        Go back
      </button>
      <button
        type="button"
        className={`${styles.action} ${danger ? buttons.danger : buttons.primary}`}
        onClick={onConfirm}
        disabled={busy}
        data-label={confirmLabel}
      >
        {busy ? busyLabel : confirmLabel}
      </button>
    </div>
  );
}
