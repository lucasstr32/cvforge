import type { FormEvent } from "react";
import { templateMessage } from "../lib/templates";
import { FileDrop } from "./FileDrop";
import { Spinner } from "./Spinner";
import styles from "./TemplateUploadView.module.css";
import { MessageLine } from "./ui/Field";

type TemplateUploadViewProps = {
  busy: boolean;
  /** The name of the chosen file, or undefined when none is chosen. */
  fileName: string | undefined;
  /** The code of a failed upload, if any. It is turned into a message here. */
  error: string | undefined;
  onFiles: (files: File[]) => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
};

/** The upload card for a new template. All state lives in TemplateUploadPanel. */
export function TemplateUploadView({
  busy,
  fileName,
  error,
  onFiles,
  onSubmit,
}: TemplateUploadViewProps) {
  return (
    <form
      className={`card ${styles.form}`}
      onSubmit={onSubmit}
      aria-busy={busy}
    >
      <div className={styles.text}>
        <h2>Upload a new template</h2>
        <p className="muted">
          Choose the Word file. We read it and show you what we found. Nothing
          changes until you confirm.
        </p>
      </div>
      <FileDrop
        buttonLabel="Choose file"
        accept=".docx"
        busy={busy}
        onFiles={onFiles}
        input={{
          name: "file",
          // A dropped file is kept by the page, not by the input.
          required: fileName === undefined,
          "aria-label": "Template file",
        }}
      >
        Drop the Word file here, or
      </FileDrop>
      {/* The chosen file, and then the room for a refusal: both always there. */}
      <p className={`truncate ${styles.fileName}`} aria-live="polite">
        {fileName === undefined ? "No file chosen yet." : fileName}
      </p>
      <MessageLine
        hint="Word file (.docx), up to 5 MB."
        error={error !== undefined ? templateMessage(error) : undefined}
        lines={4}
      />
      <button type="submit" disabled={busy}>
        {busy ? <Spinner label="Uploading…" /> : "Upload and analyse"}
      </button>
    </form>
  );
}
