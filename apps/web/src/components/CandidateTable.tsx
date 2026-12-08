import {
  actionMessage,
  displayName,
  failureMessage,
  statusHelp,
  statusLabel,
  type CandidateRow,
} from "../lib/candidates";
import { isFinal } from "../lib/report-polling";
import styles from "./CandidateTable.module.css";
import { Tooltip } from "./Tooltip";

/**
 * The candidates of a position. The status is text, not only a colour. A ready report has a
 * download link, and the position has one for all its ready reports. While a new report is
 * made, the link keeps pointing at the previous one. Generate again and Upload updated CV are
 * offered once the latest report is final. Delete is offered to Managers only, in any status
 * (the page passes `onDelete` only to them).
 */
export type CandidateActions = {
  /** The candidate whose action is running, if any. One at a time. */
  busyId: string | null;
  /** The code of the last failed action (none: undefined), and who it was for. */
  error: { candidateId: string; code: string | undefined } | null;
  onRegenerate: (candidateId: string) => void;
  onUploadCv: (candidateId: string, file: File) => void;
  /** Set for Managers only. It asks for confirmation; it does not delete by itself. */
  onDelete?: (candidateId: string) => void;
};

/** An arrow into a tray. Decorative: the link's aria-label names it. */
function DownloadIcon() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M12 3v12m0 0l-4-4m4 4l4-4M4 17v3h16v-3" />
    </svg>
  );
}

/** An arrow out of a tray. Decorative: the file input's aria-label names it. */
function UploadIcon() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M12 15V3m0 0L8 7m4-4l4 4M4 17v3h16v-3" />
    </svg>
  );
}

/** A bin. Decorative: the button's aria-label names it. */
function TrashIcon() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 10v6M14 10v6" />
    </svg>
  );
}

export function CandidateTable({
  candidates,
  positionId,
  actions,
}: {
  candidates: CandidateRow[];
  positionId: string;
  actions: CandidateActions;
}) {
  if (candidates.length === 0) {
    return <p>No candidates yet. Upload CVs above to start.</p>;
  }
  const anyReady = candidates.some((c) => c.download_report_id !== null);
  return (
    <>
      {anyReady && (
        <div className={styles.toolbar}>
          <a
            className="buttonLink buttonLinkPrimary"
            href={`/api/positions/${positionId}/download`}
          >
            Download all
          </a>
        </div>
      )}
      <div className={styles.scroll}>
        <table className={styles.table}>
          <caption className={styles.caption}>Candidates</caption>
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col" className={styles.colReport}>
                Report
              </th>
              <th scope="col" className={styles.colIcon}>
                Download
              </th>
              <th scope="col" className={styles.colIcon}>
                Upload updated CV
              </th>
              <th scope="col" className={styles.colActions}>
                Actions
              </th>
            </tr>
          </thead>
          <tbody>
            {candidates.map((candidate) => (
              <tr key={candidate.id}>
                <td>
                  <span className="truncate" title={displayName(candidate)}>
                    {displayName(candidate)}
                  </span>
                </td>
                <td>
                  <StatusBadge candidate={candidate} />
                  {candidate.report_status === "failed" && (
                    <p className={styles.reason}>
                      {failureMessage(candidate.error_code)}
                    </p>
                  )}
                </td>
                <td>
                  {candidate.download_report_id !== null && (
                    <Tooltip text="Download the report" interactive>
                      <a
                        className={styles.iconLink}
                        href={`/api/reports/${candidate.download_report_id}/file`}
                        aria-label={`Download report for ${displayName(candidate)}`}
                      >
                        <DownloadIcon />
                      </a>
                    </Tooltip>
                  )}
                </td>
                <td>
                  {isFinal(candidate.report_status) && (
                    <Tooltip text="Upload an updated CV" interactive>
                      <label
                        className={styles.iconLink}
                        aria-disabled={actions.busyId !== null}
                      >
                        <UploadIcon />
                        <input
                          type="file"
                          accept="application/pdf,.pdf"
                          className={styles.fileInput}
                          disabled={actions.busyId !== null}
                          aria-label={`Upload updated CV for ${displayName(candidate)}`}
                          onChange={(event) => {
                            const file = event.target.files?.[0];
                            event.target.value = ""; // the same file can be chosen again
                            if (file) actions.onUploadCv(candidate.id, file);
                          }}
                        />
                      </label>
                    </Tooltip>
                  )}
                </td>
                <td>
                  <div className={styles.actions}>
                    {isFinal(candidate.report_status) && (
                      <Tooltip
                        text="Make a new report from the CV, with the template in use."
                        interactive
                      >
                        <button
                          type="button"
                          disabled={actions.busyId !== null}
                          aria-label={`Generate again for ${displayName(candidate)}`}
                          onClick={() => actions.onRegenerate(candidate.id)}
                        >
                          Generate again
                        </button>
                      </Tooltip>
                    )}
                    {actions.onDelete && (
                      <Tooltip text="Delete this candidate" interactive>
                        <button
                          type="button"
                          disabled={actions.busyId !== null}
                          aria-label={`Delete ${displayName(candidate)}`}
                          className={styles.dangerIcon}
                          onClick={() => actions.onDelete?.(candidate.id)}
                        >
                          <TrashIcon />
                        </button>
                      </Tooltip>
                    )}
                  </div>
                  {actions.error?.candidateId === candidate.id && (
                    <p role="alert" className={styles.reason}>
                      {actionMessage(actions.error.code)}
                    </p>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function StatusBadge({ candidate }: { candidate: CandidateRow }) {
  const help = statusHelp(
    candidate.report_status,
    candidate.is_outdated,
    candidate.error_code,
  );
  const badge = (
    <span
      role="status"
      className={`${styles.badge} ${styles[badgeClass(candidate)] ?? ""}`}
    >
      {statusLabel(candidate.report_status, candidate.is_outdated)}
    </span>
  );
  return help ? <Tooltip text={help}>{badge}</Tooltip> : badge;
}

function badgeClass(candidate: CandidateRow): string {
  if (candidate.report_status === "ready" && candidate.is_outdated)
    return "outdated";
  return candidate.report_status ?? "unknown";
}
