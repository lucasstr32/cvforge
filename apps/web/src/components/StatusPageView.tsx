import Link from "next/link";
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
      <h1>{title}</h1>
      <p>{message}</p>
      {reference ? (
        <p className={styles.reference}>
          Reference: <code>{reference}</code>
        </p>
      ) : null}
      <div className={styles.row}>
        {onRetry ? (
          <button type="button" onClick={onRetry}>
            Try again
          </button>
        ) : null}
        <Link href="/positions" className="buttonLink">
          Back to Positions
        </Link>
      </div>
    </main>
  );
}
