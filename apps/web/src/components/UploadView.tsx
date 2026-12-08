import { uploadMessage } from "../lib/upload-rules";
import type { UploadItem } from "../lib/upload-client";
import styles from "./UploadView.module.css";

type UploadViewProps = {
  items: UploadItem[];
  busy: boolean;
  dragging: boolean;
  onFiles: (files: File[]) => void;
  onDraggingChange: (dragging: boolean) => void;
};

const STATE_TEXT: Record<UploadItem["state"], string> = {
  queued: "Waiting",
  uploading: "Uploading…",
  accepted: "Uploaded",
  rejected: "Not uploaded",
};

/** The drop area and the per-file results. All state lives in UploadPanel. */
export function UploadView({
  items,
  busy,
  dragging,
  onFiles,
  onDraggingChange,
}: UploadViewProps) {
  return (
    <section aria-label="Upload CVs">
      <div
        className={`${styles.drop} ${dragging ? styles.dragging : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          onDraggingChange(true);
        }}
        onDragLeave={() => onDraggingChange(false)}
        onDrop={(event) => {
          event.preventDefault();
          onDraggingChange(false);
          if (!busy) onFiles(Array.from(event.dataTransfer.files));
        }}
      >
        <p>Drop up to 10 PDF CVs here, 2 MB each, or</p>
        <label className={styles.choose}>
          Choose files
          <input
            type="file"
            multiple
            accept="application/pdf,.pdf"
            disabled={busy}
            className={styles.input}
            onChange={(event) => {
              onFiles(Array.from(event.target.files ?? []));
              event.target.value = ""; // the same file can be chosen again
            }}
          />
        </label>
      </div>
      {items.length > 0 && (
        <ul className={styles.results} aria-live="polite">
          {items.map((item, index) => (
            <li key={index}>
              <span>{item.name}</span>{" "}
              <span className={styles.state}>
                {STATE_TEXT[item.state]}
                {item.state === "rejected" && `: ${uploadMessage(item.code)}`}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
