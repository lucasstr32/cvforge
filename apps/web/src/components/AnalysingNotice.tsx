import { Spinner } from "./Spinner";
import styles from "./AnalysingNotice.module.css";

/** Shown while the template is analysed. The server does it, so the Manager can leave. */
export function AnalysingNotice() {
  return (
    <div
      className={`card ${styles.notice}`}
      aria-live="polite"
      aria-busy="true"
    >
      <Spinner label="Analysing the template… this can take several minutes." />
      <p className="muted">
        We are finding where each piece of information goes. The list of
        elements will show here.
      </p>
      <p className="muted">
        You can leave this page: the analysis continues, and you will find the
        template under Templates.
      </p>
    </div>
  );
}
