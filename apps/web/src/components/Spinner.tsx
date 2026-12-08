import styles from "./Spinner.module.css";

/**
 * A small spinner with its text. The text carries the meaning; the ring is decoration. With
 * reduced motion the ring becomes a still dot (see the CSS).
 */
export function Spinner({ label }: { label: string }) {
  return (
    <span className={styles.spinner}>
      <span className={styles.ring} aria-hidden="true" />
      {label}
    </span>
  );
}
