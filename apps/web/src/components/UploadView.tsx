import { uploadMessage } from "../lib/upload-rules";
import type { UploadItem } from "../lib/upload-client";
import { FileDrop } from "./FileDrop";
import styles from "./UploadView.module.css";

type UploadViewProps = {
  items: UploadItem[];
  busy: boolean;
  onFiles: (files: File[]) => void;
};

const STATE_TEXT: Record<UploadItem["state"], string> = {
  queued: "Waiting",
  uploading: "Uploading…",
  accepted: "Uploaded",
  rejected: "Not uploaded",
};

const STATE_BADGE: Record<UploadItem["state"], string> = {
  queued: "badge",
  uploading: "badge badgeBrand",
  accepted: "badge badgeReady",
  rejected: "badge badgeFailed",
};

/** The drop area and the per-file results. All state lives in UploadPanel. */
export function UploadView({ items, busy, onFiles }: UploadViewProps) {
  return (
    <section aria-label="Upload CVs" className={styles.section}>
      <FileDrop
        buttonLabel="Choose files"
        accept="application/pdf,.pdf"
        multiple
        busy={busy}
        onFiles={onFiles}
      >
        Drop up to 10 PDF CVs here, 2 MB each, or
      </FileDrop>
      {/* Always there, always the same height: the table below never moves. */}
      <div
        className={styles.results}
        aria-live="polite"
        role="region"
        aria-label="Upload results"
        tabIndex={items.length > 0 ? 0 : undefined}
      >
        {items.length === 0 ? (
          <p className="muted">The files you choose are listed here.</p>
        ) : (
          <ul>
            {items.map((item, index) => (
              <li key={index}>
                <span className="truncate" title={item.name}>
                  {item.name}
                </span>
                <span className={STATE_BADGE[item.state]}>
                  {STATE_TEXT[item.state]}
                </span>
                {item.state === "rejected" && (
                  <span className={`muted ${styles.reason}`}>
                    {uploadMessage(item.code)}
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
