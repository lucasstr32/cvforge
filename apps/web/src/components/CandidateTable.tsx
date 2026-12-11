"use client";

import { useState } from "react";
import {
  actionMessage,
  displayName,
  failureMessage,
  isOutdated,
  isStopped,
  statusHelp,
  statusLabel,
  stopMessage,
  updateOutdatedMessage,
  type CandidateRow,
} from "../lib/candidates";
import { isFinal } from "../lib/report-polling";
import buttons from "./buttons.module.css";
import styles from "./CandidateTable.module.css";
import { Modal } from "./Modal";
import { Tooltip } from "./Tooltip";
import { Icon } from "./ui/Icon";
import { IconButton } from "./ui/IconAction";
import { Toast } from "./ui/Toast";

/** Stands in for a candidate's id while the action is for every outdated report. */
export const ALL_OUTDATED = "all-outdated";

/**
 * The candidates of a position. The status is text, not only a colour. A ready report has a
 * download link, and the position has one for all its ready reports. While a new report is
 * made, the link keeps pointing at the previous one. While the latest report is in progress,
 * Stop takes the place of Generate again. Generate again and Upload updated CV are
 * offered once the latest report is final. Update outdated reports does the first for every
 * outdated report at once. Delete is offered to Managers only, in any status
 * (the page passes `onDelete` only to them).
 */
export type CandidateActions = {
  /** The candidate whose action is running, or ALL_OUTDATED, if any. One at a time. */
  busyId: string | null;
  /** The code of the last failed action (none: undefined), who it was for, and whether it was a stop. */
  error: { id: string; code: string | undefined; stop?: boolean } | null;
  onRegenerate: (candidateId: string) => void;
  /** Stops the latest report of the candidate. */
  onStop: (candidateId: string) => void;
  onRegenerateOutdated: () => void;
  onUploadCv: (candidateId: string, file: File) => void;
  /** Set for Managers only. It asks for confirmation; it does not delete by itself. */
  onDelete?: (candidateId: string) => void;
  /** Called when the message of a failed action is closed. */
  onDismissError: () => void;
};

export function CandidateTable({
  candidates,
  positionId,
  actions,
}: {
  candidates: CandidateRow[];
  positionId: string;
  actions: CandidateActions;
}) {
  // The candidate whose outdated report is about to be downloaded, if the question is open.
  const [askingId, setAskingId] = useState<string | null>(null);
  const asked = candidates.find((c) => c.id === askingId);
  const anyReady = candidates.some((c) => c.download_report_id !== null);
  const outdated = candidates.filter(isOutdated).length;
  return (
    <section aria-labelledby="candidates-title" className={styles.section}>
      <div className={styles.header}>
        <h2 id="candidates-title">Candidates</h2>
        <div className={styles.headerActions}>
          {outdated > 0 && (
            <Tooltip
              text="Make every outdated report again, with the current CV and the template in use."
              interactive
            >
              <button
                type="button"
                disabled={actions.busyId !== null}
                onClick={actions.onRegenerateOutdated}
              >
                {actions.busyId === ALL_OUTDATED
                  ? "Updating…"
                  : `Update outdated reports (${outdated})`}
              </button>
            </Tooltip>
          )}
          {anyReady && (
            <a
              className="buttonLink buttonLinkPrimary"
              href={`/api/positions/${positionId}/download`}
            >
              <Icon name="download" />
              Download all
            </a>
          )}
        </div>
      </div>
      {/* A failed action is told here, naming the candidate, so no row grows. */}
      <Toast
        tone="error"
        message={errorText(actions.error, candidates)}
        onDismiss={actions.onDismissError}
      />
      {candidates.length === 0 ? (
        <p className={`card ${styles.empty}`}>
          No candidates yet. Drop CVs in the box above to start.
        </p>
      ) : (
        <div className="tableCard">
          <table aria-labelledby="candidates-title">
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
                      <Tooltip text={failureMessage(candidate.error_code)}>
                        <span className={`truncate muted ${styles.reason}`}>
                          {failureMessage(candidate.error_code)}
                        </span>
                      </Tooltip>
                    )}
                  </td>
                  <td>
                    {candidate.download_report_id !== null && (
                      <Tooltip text="Download the report" interactive>
                        <a
                          className={buttons.icon}
                          href={`/api/reports/${candidate.download_report_id}/file`}
                          aria-label={`Download report for ${displayName(candidate)}`}
                          onClick={(event) => {
                            if (!candidate.is_outdated) return;
                            event.preventDefault();
                            setAskingId(candidate.id);
                          }}
                        >
                          <Icon name="download" />
                        </a>
                      </Tooltip>
                    )}
                  </td>
                  <td>
                    {isFinal(candidate.report_status) && (
                      <Tooltip text="Upload an updated CV" interactive>
                        <label
                          className={buttons.icon}
                          aria-disabled={actions.busyId !== null}
                        >
                          <Icon name="upload" />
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
                    <div className={buttons.row}>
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
                      {!isFinal(candidate.report_status) && (
                        <Tooltip
                          text="Stop making this report. You can generate it again."
                          interactive
                        >
                          <button
                            type="button"
                            disabled={actions.busyId !== null}
                            aria-label={`Stop the report for ${displayName(candidate)}`}
                            onClick={() => actions.onStop(candidate.id)}
                          >
                            Stop
                          </button>
                        </Tooltip>
                      )}
                      {actions.onDelete && (
                        <IconButton
                          icon="trash"
                          tip="Delete"
                          label={`Delete ${displayName(candidate)}`}
                          danger
                          apart
                          disabled={actions.busyId !== null}
                          onClick={() => actions.onDelete?.(candidate.id)}
                        />
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {asked !== undefined && asked.download_report_id !== null && (
        <Modal labelledBy="outdated-title" onClose={() => setAskingId(null)}>
          <h2 id="outdated-title">Download an outdated report?</h2>
          <p>
            This report was made with an older CV or template version. Download
            it anyway, or generate it again with the current ones.
          </p>
          <div className={`${buttons.row} ${styles.dialogButtons}`}>
            <button type="button" onClick={() => setAskingId(null)}>
              Go back
            </button>
            <button
              type="button"
              disabled={actions.busyId !== null}
              onClick={() => {
                actions.onRegenerate(asked.id);
                setAskingId(null);
              }}
            >
              Generate again
            </button>
            <a
              className="buttonLink buttonLinkPrimary"
              href={`/api/reports/${asked.download_report_id}/file`}
              onClick={() => setAskingId(null)}
            >
              Download anyway
            </a>
          </div>
        </Modal>
      )}
    </section>
  );
}

function errorText(
  error: CandidateActions["error"],
  candidates: CandidateRow[],
): string | undefined {
  if (error === null) return undefined;
  if (error.id === ALL_OUTDATED) return updateOutdatedMessage(error.code);
  const failed = candidates.find((c) => c.id === error.id);
  const words = error.stop
    ? stopMessage(error.code)
    : actionMessage(error.code);
  return `${failed ? displayName(failed) : "This candidate"}: ${words}`;
}

/** The failed status needs no tooltip: the reason is on the line under it, with its own. */
function StatusBadge({ candidate }: { candidate: CandidateRow }) {
  const help =
    candidate.report_status === "failed"
      ? undefined
      : statusHelp(
          candidate.report_status,
          candidate.is_outdated,
          candidate.error_code,
        );
  const badge = (
    <span
      role="status"
      className={`badge ${styles.status} ${badgeClass(candidate)}`}
    >
      {statusLabel(
        candidate.report_status,
        candidate.is_outdated,
        candidate.error_code,
      )}
    </span>
  );
  return help ? <Tooltip text={help}>{badge}</Tooltip> : badge;
}

function badgeClass(candidate: CandidateRow): string {
  if (candidate.report_status === "ready")
    return candidate.is_outdated ? "badgeWarn" : "badgeReady";
  if (isStopped(candidate.report_status, candidate.error_code)) return ""; // neutral
  if (candidate.report_status === "failed") return "badgeFailed";
  return isFinal(candidate.report_status) ? "" : "badgeBrand";
}
