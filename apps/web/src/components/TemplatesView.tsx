import type { ReactNode } from "react";
import styles from "./TemplatesView.module.css";

/** The Templates page: upload on the left, the versions on the right; stacked when narrow. */
export function TemplatesView({
  upload,
  versions,
}: {
  upload: ReactNode;
  versions: ReactNode;
}) {
  return (
    <main className={styles.page}>
      <h1>Templates</h1>
      <p>The template in use stays in use until you confirm a new one.</p>
      <div className={styles.columns}>
        {upload}
        {versions}
      </div>
    </main>
  );
}
