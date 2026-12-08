"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  deleteCandidate,
  regenerateReport,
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
import { CandidateTable } from "./CandidateTable";
import { DeleteDialog } from "./DeleteDialog";

/**
 * The candidate table, kept current: while any report is in progress it polls the statuses,
 * and it stops when all are final. A new list from the server (after an upload or an action)
 * replaces ours. It also runs the two candidate actions, one at a time. A Manager can also
 * delete a candidate, after a confirmation naming them.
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
    candidateId: string;
    code: string | undefined;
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

  async function run(candidateId: string, action: () => Promise<ActionResult>) {
    setBusyId(candidateId);
    setError(null);
    const result = await action();
    if (!result.ok) setError({ candidateId, code: result.code });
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
          onRegenerate: (id) => void run(id, () => regenerateReport(id)),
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
