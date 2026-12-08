import { readableDay } from "../lib/dates";
import { errorMessage, type Position } from "../lib/positions";
import styles from "./PositionsView.module.css";

type PositionsViewProps = {
  positions: Position[];
  /** The code of a failed create, if any. It is turned into a message here. */
  error: string | undefined;
  createAction: (formData: FormData) => Promise<void>;
};

const MAX_LENGTH = 200;

export function PositionsView({
  positions,
  error,
  createAction,
}: PositionsViewProps) {
  return (
    <main className={styles.page}>
      <h1>Positions</h1>
      <div className={styles.columns}>
        <form action={createAction} className={styles.form}>
          <h2>New position</h2>
          {error !== undefined && (
            <p role="alert" className={styles.error}>
              {errorMessage(error)}
            </p>
          )}
          <label>
            Job title
            <input
              name="jobTitle"
              type="text"
              maxLength={MAX_LENGTH}
              required
            />
          </label>
          <label>
            Hiring company
            <input
              name="hiringCompany"
              type="text"
              maxLength={MAX_LENGTH}
              required
            />
          </label>
          <button type="submit">Create position</button>
        </form>
        <section aria-label="Existing positions">
          {positions.length === 0 ? (
            <p>No positions yet. Create the first one with the form.</p>
          ) : (
            <ul className={styles.list}>
              {positions.map((position) => (
                <li key={position.id}>
                  <a href={`/positions/${position.id}`}>
                    <span
                      className={`truncate ${styles.company}`}
                      title={position.hiring_company}
                    >
                      {position.hiring_company}
                    </span>
                    <span aria-hidden="true">—</span>
                    <strong
                      className={`truncate ${styles.title}`}
                      title={position.job_title}
                    >
                      {position.job_title}
                    </strong>
                    <span aria-hidden="true">—</span>
                    <span className={styles.date}>
                      {readableDay(position.created_at)}
                    </span>
                  </a>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </main>
  );
}
