import { Spinner } from "./Spinner";
import styles from "./AnalysingNotice.module.css";
import { MessageLine } from "./ui/Field";

type AnalysingNoticeProps = {
  /** Stops the analysis. Managers only, like the page. */
  onStop: () => void;
  /** True while the stop is being asked for. */
  stopping: boolean;
  /** The words of a refused stop, if any. */
  error?: string;
};

/** Shown while the template is analysed. The server does it, so the Manager can leave. */
export function AnalysingNotice({
  onStop,
  stopping,
  error,
}: AnalysingNoticeProps) {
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
      <div className={styles.stop}>
        <button type="button" onClick={onStop} disabled={stopping}>
          {stopping ? "Stopping…" : "Stop analysis"}
        </button>
        <MessageLine error={error} lines={2} />
      </div>
    </div>
  );
}
