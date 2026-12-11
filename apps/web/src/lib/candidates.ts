/** How the candidate table words things. Pure, so it is tested without a page. */

export type CandidateRow = {
  id: string;
  display_name: string | null;
  file_name: string | null;
  report_id: string | null;
  report_status: string | null;
  error_code: string | null;
  is_outdated: boolean;
  /** The newest ready report that is not superseded: what the Download link points to. */
  download_report_id: string | null;
};

/** The file name stands in until the name is extracted from the CV. */
export function displayName(candidate: CandidateRow): string {
  return candidate.display_name ?? candidate.file_name ?? "Unnamed CV";
}

const STATUS_LABELS: Record<string, string> = {
  queued: "Queued",
  reading_cv: "Reading CV",
  extracting: "Extracting data",
  rendering: "Writing report",
  ready: "Ready",
  failed: "Failed",
};

/** The reports "Update outdated reports" makes again: the same rule as the API. */
export const isOutdated = (candidate: CandidateRow): boolean =>
  candidate.report_status === "ready" && candidate.is_outdated;

/** A report the user stopped: it is `failed` with the code STOPPED, but it is not a failure. */
export const isStopped = (status: string | null, errorCode: string | null) =>
  status === "failed" && errorCode === "STOPPED";

/** A ready report that is out of date is shown as Outdated, whatever else is true of it. */
export function statusLabel(
  status: string | null,
  isOutdated = false,
  errorCode: string | null = null,
): string {
  if (isStopped(status, errorCode)) return "Stopped";
  if (status === "ready" && isOutdated) return "Outdated";
  return (status !== null && STATUS_LABELS[status]) || "Unknown";
}

const IN_PROGRESS = new Set([
  "queued",
  "reading_cv",
  "extracting",
  "rendering",
]);

/** The tooltip for a status badge, or undefined when there is nothing to add. */
export function statusHelp(
  status: string | null,
  isOutdated: boolean,
  errorCode: string | null,
): string | undefined {
  if (status === "ready" && isOutdated)
    return "This report was made with an earlier template version. Press Generate again to update it.";
  if (status === "ready") return "The report is ready to download.";
  if (status === "failed") return failureMessage(errorCode);
  if (status !== null && IN_PROGRESS.has(status))
    return "In progress, usually 1–2 minutes.";
  return undefined;
}

// The same messages as the catalog in docs/error-handling.md. Only a code reaches the browser, never text.
const FAILURE_MESSAGES: Record<string, string> = {
  PDF_ENCRYPTED:
    "This PDF is password-protected. Please upload an unprotected copy.",
  PDF_UNREADABLE:
    "We couldn't read this PDF. Try exporting it again from the original document.",
  TOO_MANY_PAGES: "This PDF has more than 7 pages. Please upload the CV only.",
  NOT_A_CV:
    "This document doesn't look like a CV. Check the file and upload it again.",
  MULTIPLE_CANDIDATES:
    "This file seems to contain more than one CV. Please upload one CV per file.",
  AI_BUSY:
    "The AI service is busy right now. Your report wasn't generated — try 'Generate again' in a few minutes.",
  AI_DAILY_LIMIT:
    "The daily AI limit has been reached. Your report wasn't generated — try 'Generate again' tomorrow.",
  AI_UNAVAILABLE:
    "The AI service is unavailable. Please try again later; if it persists, contact support.",
  AI_REJECTED_CONTENT:
    "The AI service declined to process this document. Please check the file or prepare this report manually.",
  NO_TEMPLATE: "No template in use — ask a Manager.",
  EXTRACTION_INVALID:
    "We couldn't extract the data reliably from this CV. Try 'Generate again'.",
  STOPPED: "Stopped by a user. You can generate it again.",
};

export function failureMessage(code: string | null): string {
  return (
    (code !== null && FAILURE_MESSAGES[code]) ||
    "The report could not be generated. Try 'Generate again'."
  );
}

/** The same for "Stop": the report is no longer in progress, so there is nothing to stop. */
export function stopMessage(code: string | undefined): string {
  if (code === "INVALID_STATE")
    return "This report has already finished. Refresh the page.";
  if (code === "NOT_FOUND")
    return "This report no longer exists. Refresh the page.";
  return actionMessage(code);
}

// Only a code reaches the browser. The same codes as the API, worded for the two actions.
const ACTION_MESSAGES: Record<string, string> = {
  INVALID_STATE:
    "A report is being made for this candidate. Try again when it is done.",
  NOT_FOUND: "This candidate no longer exists. Refresh the page.",
  UNAUTHENTICATED: "Your session has ended. Sign in again.",
  UNSUPPORTED_FILE: "This file is not a PDF.",
  FILE_TOO_LARGE: "This file is larger than 2 MB. Please upload a smaller PDF.",
  REQUEST_TOO_LARGE:
    "This file is larger than 2 MB. Please upload a smaller PDF.",
  STORAGE_UNAVAILABLE: "The file could not be saved. Please try again.",
};

/** The same for "Update outdated reports", which is about the position, not a candidate. */
export function updateOutdatedMessage(code: string | undefined): string {
  const messages: Record<string, string> = {
    INVALID_STATE:
      "A report of this position has just started. Refresh the page and try again.",
    NOT_FOUND: "This position no longer exists. Refresh the page.",
  };
  return (code !== undefined && messages[code]) || actionMessage(code);
}

/** Unknown codes, and no code at all, get the generic message. */
export function actionMessage(code: string | undefined): string {
  return (
    (code !== undefined && ACTION_MESSAGES[code]) ||
    "Something went wrong. Please try again."
  );
}

/** The deletion dialogs. Only a code reaches the browser. */
export function deleteMessage(code: string | undefined): string {
  const messages: Record<string, string> = {
    FORBIDDEN: "Only Managers can delete.",
    INVALID_STATE: "This is in use, so it can't be deleted.",
    NOT_FOUND: "This was already deleted. Refresh the page.",
    UNAUTHENTICATED: "Your session has ended. Sign in again.",
  };
  return (
    (code !== undefined && messages[code]) ||
    "Something went wrong. Please try again."
  );
}
