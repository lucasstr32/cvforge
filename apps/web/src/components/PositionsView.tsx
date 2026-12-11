import { readableDay } from "../lib/dates";
import type { CreateFailure } from "../lib/position-errors";
import type { Position } from "../lib/positions";
import { NewPositionForm } from "./NewPositionForm";
import styles from "./PositionsView.module.css";
import { Icon } from "./ui/Icon";
import { PageHeader } from "./ui/PageHeader";

type PositionsViewProps = {
  positions: Position[];
  createAction: (
    previous: CreateFailure | null,
    formData: FormData,
  ) => Promise<CreateFailure | null>;
};

export function PositionsView({ positions, createAction }: PositionsViewProps) {
  return (
    <main>
      <PageHeader
        title="Positions"
        description="The roles you are filling. Open one to add CVs and get the reports."
      />
      <div className={styles.columns}>
        <NewPositionForm action={createAction} />
        <section aria-label="Existing positions">
          {positions.length === 0 ? (
            <p className={`card ${styles.empty}`}>
              No positions yet. Fill in the form to create the first one, then
              add CVs to it.
            </p>
          ) : (
            <ul className={styles.list}>
              {positions.map((position) => (
                <li key={position.id}>
                  <a href={`/positions/${position.id}`}>
                    <span className={styles.text}>
                      <strong className="truncate" title={position.job_title}>
                        {position.job_title}
                      </strong>
                      <span
                        className="truncate muted"
                        title={position.hiring_company}
                      >
                        {position.hiring_company}
                      </span>
                    </span>
                    <span className={`muted ${styles.date}`}>
                      {readableDay(position.created_at)}
                    </span>
                    <Icon name="chevron" size={16} />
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
