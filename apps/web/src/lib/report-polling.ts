/**
 * Keeps the candidate table current while reports are being made. The browser asks for the
 * statuses every 3 s and stops by itself once every report is final.
 */
import type { CandidateRow } from "./candidates";

export type ReportStatusRow = {
  report_id: string;
  candidate_id: string;
  status: string;
  error_code: string | null;
  is_outdated: boolean;
  download_report_id: string | null;
};

export const POLL_INTERVAL_MS = 3000;

/** A candidate without a report has nothing to wait for. */
export function isFinal(status: string | null): boolean {
  return status === null || status === "ready" || status === "failed";
}

export function applyStatuses(
  rows: CandidateRow[],
  statuses: ReportStatusRow[],
): CandidateRow[] {
  const byCandidate = new Map(statuses.map((s) => [s.candidate_id, s]));
  return rows.map((row) => {
    const latest = byCandidate.get(row.id);
    if (!latest) return row;
    return {
      ...row,
      report_id: latest.report_id,
      report_status: latest.status,
      error_code: latest.error_code,
      is_outdated: latest.is_outdated,
      download_report_id: latest.download_report_id,
    };
  });
}

/** Returns a function that stops the polling. A failed request is simply tried again. */
export function startPolling(
  fetchStatuses: () => Promise<ReportStatusRow[]>,
  onUpdate: (statuses: ReportStatusRow[]) => void,
): () => void {
  let stopped = false;
  let running = false;
  const timer = setInterval(async () => {
    if (running) return; // the last request is still out
    running = true;
    try {
      const statuses = await fetchStatuses();
      if (stopped) return;
      onUpdate(statuses);
      if (statuses.every((s) => isFinal(s.status))) stop();
    } catch {
      // The next tick asks again.
    } finally {
      running = false;
    }
  }, POLL_INTERVAL_MS);

  function stop() {
    stopped = true;
    clearInterval(timer);
  }
  return stop;
}

export async function fetchReportStatuses(
  positionId: string,
): Promise<ReportStatusRow[]> {
  const response = await fetch(
    `/api/positions/${encodeURIComponent(positionId)}/reports`,
    { cache: "no-store" },
  );
  if (!response.ok) throw new Error("could not load the statuses");
  return response.json();
}
