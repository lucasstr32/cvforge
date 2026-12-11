import Link from "next/link";
import type { ReactNode } from "react";
import { Icon } from "./Icon";
import styles from "./PageHeader.module.css";

type PageHeaderProps = {
  title: ReactNode;
  /** One line that says what the page is for. */
  description?: ReactNode;
  /** Where the page was opened from. */
  back?: { href: string; label: string };
  /** The page's buttons, the main one last. */
  actions?: ReactNode;
  /** The actions are two groups, on their own line: one at each end, so they are not mixed up. */
  split?: boolean;
};

/** The top of every signed-in page, so the title and the main action are always in one place. */
export function PageHeader({
  title,
  description,
  back,
  actions,
  split = false,
}: PageHeaderProps) {
  return (
    <header className={styles.header}>
      {back && (
        <Link href={back.href} className={styles.back}>
          <Icon name="back" size={16} />
          {back.label}
        </Link>
      )}
      <div className={styles.row}>
        <div className={styles.text}>
          <h1>{title}</h1>
          {description && <p className="muted">{description}</p>}
        </div>
        {actions && (
          <div
            className={`${styles.actions} ${split ? styles.actionsSplit : ""}`}
          >
            {actions}
          </div>
        )}
      </div>
    </header>
  );
}
