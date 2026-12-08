import type { FormEvent } from "react";
import { templateMessage } from "../lib/templates";
import { Spinner } from "./Spinner";
import styles from "./TemplateUploadView.module.css";

type TemplateUploadViewProps = {
  busy: boolean;
  /** The code of a failed upload, if any. It is turned into a message here. */
  error: string | undefined;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
};

/** The upload card for a new template. All state lives in TemplateUploadPanel. */
export function TemplateUploadView({
  busy,
  error,
  onSubmit,
}: TemplateUploadViewProps) {
  return (
    <form className={styles.card} onSubmit={onSubmit} aria-busy={busy}>
      <h2>Upload a new template</h2>
      <p>
        Choose the Word file (.docx, up to 5 MB). We read it and show you what
        we found. Nothing changes until you confirm.
      </p>
      {error !== undefined && (
        <p role="alert" className={styles.error}>
          {templateMessage(error)}
        </p>
      )}
      <input
        name="file"
        type="file"
        accept=".docx"
        required
        disabled={busy}
        aria-label="Template file"
      />
      <button type="submit" disabled={busy}>
        {busy ? <Spinner label="Uploading…" /> : "Upload and analyze"}
      </button>
    </form>
  );
}
