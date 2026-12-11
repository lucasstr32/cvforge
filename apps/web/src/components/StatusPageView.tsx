import Link from "next/link";
import buttons from "./buttons.module.css";
import styles from "./StatusPageView.module.css";

type StatusPageViewProps = {
  title: string;
  message: string;
  /** A reference the server log also holds, shown so a user can quote it. Never error text. */
  reference?: string;
  onRetry?: () => void;
};

/** The page shown when a page fails to load or does not exist. */
export function StatusPageView({
  title,
  message,
  reference,
  onRetry,
}: StatusPageViewProps) {
  return (
    <main className={styles.page}>
      <div className="card">
        <div className={styles.text}>
          <h1>{title}</h1>
          <p className="muted">{message}</p>
          {reference ? (
            <p className="muted">
              Reference: <code>{reference}</code>
            </p>
          ) : null}
        </div>
        <div className={styles.row}>
          {onRetry ? (
            <button type="button" className={buttons.primary} onClick={onRetry}>
              Try again
            </button>
          ) : null}
          <Link
            href="/positions"
            className={onRetry ? "buttonLink" : "buttonLink buttonLinkPrimary"}
          >
            Back to Positions
          </Link>
        </div>
      </div>
    </main>
  );
}
