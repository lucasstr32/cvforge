import { readableDay } from "../lib/dates";
import styles from "./PositionHeading.module.css";

/**
 * The title of a position page, in the same order as the list: Company — Position — Date.
 * It wraps instead of cutting long values, so the page title never hides anything.
 */
export function PositionHeading({
  company,
  title,
  createdAt,
}: {
  company: string;
  title: string;
  createdAt: string;
}) {
  return (
    <h1 className={styles.heading}>
      {company} — {title} —{" "}
      <time dateTime={createdAt}>{readableDay(createdAt)}</time>
    </h1>
  );
}
