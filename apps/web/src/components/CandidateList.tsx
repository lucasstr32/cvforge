"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  deleteCandidate,
  regenerateOutdated,
  regenerateReport,
  stopReport,
  uploadUpdatedCv,
  type ActionResult,
} from "../lib/candidate-actions-client";
import { displayName, type CandidateRow } from "../lib/candidates";
import {
  applyStatuses,
  fetchReportStatuses,
  isFinal,
  startPolling,
} from "../lib/report-polling";
import { ALL_OUTDATED, CandidateTable } from "./CandidateTable";
import { DeleteDialog } from "./DeleteDialog";

/**
 * The candidate table, kept current: while any report is in progress it polls the statuses,
 * and it stops when all are final. A new list from the server (after an upload or an action)
 * replaces ours. It also runs the candidate actions (generate again, stop, upload) and the
 * update of every outdated report, one at a time. A Manager can also delete a candidate, after
 * a confirmation naming them.
 */
export function CandidateList({
  positionId,
  candidates,
  canDelete,
}: {
  positionId: string;
  candidates: CandidateRow[];
  canDelete: boolean;
}) {
  const router = useRouter();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<{
    id: string;
    code: string | undefined;
    stop?: boolean;
  } | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null); // asking about this candidate
  const [deleteError, setDeleteError] = useState<string>();
  const [rows, setRows] = useState(candidates);
  const [fromServer, setFromServer] = useState(candidates);
  if (fromServer !== candidates) {
    // A new list from the server (after an upload) replaces the one we were updating.
    setFromServer(candidates);
    setRows(candidates);
  }

  const inProgress = rows.some((row) => !isFinal(row.report_status));
  useEffect(() => {
    if (!inProgress) return;
    return startPolling(
      () => fetchReportStatuses(positionId),
      (statuses) => setRows((current) => applyStatuses(current, statuses)),
    );
  }, [inProgress, positionId]);

  /** `id` is the candidate the action is for, or ALL_OUTDATED. */
  async function run(
    id: string,
    action: () => Promise<ActionResult>,
    stop = false,
  ) {
    setBusyId(id);
    setError(null);
    const result = await action();
    if (!result.ok) setError({ id, code: result.code, stop });
    setBusyId(null);
    // Success or not, the server knows the truth: a new report to follow, or a report that
    // was already in progress.
    router.refresh();
  }

  async function confirmDelete(candidateId: string) {
    setBusyId(candidateId);
    setDeleteError(undefined);
    const result = await deleteCandidate(candidateId);
    setBusyId(null);
    if (result.ok) {
      setDeleting(null);
      router.refresh();
    } else {
      setDeleteError(result.code ?? "UNKNOWN");
    }
  }

  const asked = rows.find((row) => row.id === deleting);
  return (
    <>
      <CandidateTable
        candidates={rows}
        positionId={positionId}
        actions={{
          busyId,
          error,
          onDismissError: () => setError(null),
          onRegenerate: (id) => void run(id, () => regenerateReport(id)),
          onStop: (id) => {
            // The report's id, so a late click cannot stop a newer report.
            const reportId = rows.find((row) => row.id === id)?.report_id;
            if (reportId) void run(id, () => stopReport(reportId), true);
          },
          onRegenerateOutdated: () =>
            void run(ALL_OUTDATED, () => regenerateOutdated(positionId)),
          onUploadCv: (id, file) =>
            void run(id, () => uploadUpdatedCv(id, file)),
          onDelete: canDelete
            ? (id) => {
                setDeleting(id);
                setDeleteError(undefined);
              }
            : undefined,
        }}
      />
      {asked && (
        <DeleteDialog
          title={`Delete ${displayName(asked)}?`}
          details="Their CV and every report made from it will be permanently deleted."
          busy={busyId !== null}
          error={deleteError}
          onConfirm={() => void confirmDelete(asked.id)}
          onCancel={() => setDeleting(null)}
        />
      )}
    </>
  );
}
