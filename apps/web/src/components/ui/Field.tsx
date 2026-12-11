import { useId, type InputHTMLAttributes } from "react";
import styles from "./Field.module.css";

type MessageLineProps = {
  id?: string;
  error?: string;
  hint?: string;
  /** How many lines of text to keep room for. */
  lines?: number;
};

/**
 * Room for one message that is there before the message is, so an error never moves the
 * controls around it. The error takes the place of the hint.
 */
export function MessageLine({ id, error, hint, lines = 1 }: MessageLineProps) {
  return (
    <div
      id={id}
      className={styles.message}
      style={{ minHeight: `${lines * 1.25}rem` }}
    >
      {error ? (
        <p role="alert" className={styles.error}>
          {error}
        </p>
      ) : (
        hint && <p>{hint}</p>
      )}
    </div>
  );
}

type FieldProps = InputHTMLAttributes<HTMLInputElement> &
  Omit<MessageLineProps, "id"> & { label: string };

/** A labelled input with room for its message under it. */
export function Field({ label, error, hint, lines, ...input }: FieldProps) {
  const id = useId();
  const messageId = `${id}-message`;
  return (
    <div className={styles.field}>
      <label htmlFor={id}>{label}</label>
      <input
        {...input}
        id={id}
        aria-describedby={messageId}
        aria-invalid={error ? true : undefined}
      />
      <MessageLine id={messageId} error={error} hint={hint} lines={lines} />
    </div>
  );
}
