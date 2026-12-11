"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { deletePosition } from "../lib/candidate-actions-client";
import buttons from "./buttons.module.css";
import { DeleteDialog } from "./DeleteDialog";
import { Icon } from "./ui/Icon";

/** The Delete position button of a Manager and its confirmation. Back to the list afterwards. */
export function DeletePositionPanel({
  positionId,
  jobTitle,
  candidateCount,
}: {
  positionId: string;
  jobTitle: string;
  candidateCount: number;
}) {
  const router = useRouter();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function confirm() {
    setBusy(true);
    setError(undefined);
    const result = await deletePosition(positionId);
    setBusy(false);
    if (result.ok) {
      router.push("/positions");
      router.refresh();
    } else {
      setError(result.code ?? "UNKNOWN");
    }
  }

  return (
    <>
      <button
        type="button"
        className={buttons.quietDanger}
        onClick={() => setAsking(true)}
        disabled={asking}
      >
        <Icon name="trash" />
        Delete position
      </button>
      {asking && (
        <DeleteDialog
          title={`Delete ${jobTitle}?`}
          details={`The position, its ${candidateCount} ${candidateCount === 1 ? "candidate" : "candidates"}, and all their CVs and reports will be permanently deleted.`}
          busy={busy}
          error={error}
          onConfirm={confirm}
          onCancel={() => {
            setAsking(false);
            setError(undefined);
          }}
        />
      )}
    </>
  );
}
