import type { ReactNode } from "react";
import styles from "./TemplatesView.module.css";
import { PageHeader } from "./ui/PageHeader";

/** The Templates page: the upload on top, the versions under it. */
export function TemplatesView({
  upload,
  versions,
}: {
  upload: ReactNode;
  versions: ReactNode;
}) {
  return (
    <main>
      <PageHeader
        title="Templates"
        description="The template in use stays in use until you confirm a new one."
      />
      <div className={styles.stack}>
        {upload}
        {versions}
      </div>
    </main>
  );
}
