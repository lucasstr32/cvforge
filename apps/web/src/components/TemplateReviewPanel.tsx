"use client";

import { useEffect, useState } from "react";
import {
  confirmTemplate,
  fetchReview,
  retryAnalysis,
  watchReview,
} from "../lib/template-review-client";
import { deleteTemplate } from "../lib/template-versions-client";
import {
  changesFrom,
  elementOf,
  suggestedChoices,
  type Choices,
  type TemplateReview,
} from "../lib/templates";
import {
  TemplateReviewView,
  type Finished,
  type Preview,
} from "./TemplateReviewView";

const NO_CHOICES: Choices = { fields: {}, sections: {} };

/**
 * Holds the review state: the latest answer, the Manager's choices, the open dialog and the
 * result. The choices start as the analyzer's suggestion and only the differences are sent.
 */
export function TemplateReviewPanel({ id }: { id: string }) {
  const [review, setReview] = useState<TemplateReview | null>(null);
  const [problem, setProblem] = useState<string>();
  const [edited, setEdited] = useState<Choices | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview>("with");
  const [dialog, setDialog] = useState<"confirm" | "cancel" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [finished, setFinished] = useState<Finished>();
  // Bumped after a retry, so polling starts again.
  const [attempt, setAttempt] = useState(0);

  useEffect(
    () => watchReview(() => fetchReview(id), setReview, setProblem),
    [id, attempt],
  );

  const tree = review?.tree ?? null;
  const choices = edited ?? (tree ? suggestedChoices(tree) : NO_CHOICES);

  // With a value for everything the choices change nothing, so the sample is not drawn again.
  const missing =
    preview === "without" && tree && elementOf(tree, choices, selected)?.outcome
      ? selected
      : null;
  const previewBody = JSON.stringify({
    ...(tree && missing !== null && changesFrom(tree, choices)),
    missing,
  });

  /** A choice shows its effect at once: the sample without that element. */
  function choose(key: string, next: Choices) {
    setEdited(next);
    setSelected(key);
    setPreview("without");
  }

  async function confirm() {
    if (!tree) return;
    setBusy(true);
    setError(undefined);
    const result = await confirmTemplate(id, changesFrom(tree, choices));
    if (result.ok) {
      setFinished({ kind: "confirmed", number: result.number });
      setDialog(null);
    } else {
      setError(result.code ?? "UNKNOWN");
    }
    setBusy(false);
  }

  async function cancel() {
    setBusy(true);
    setError(undefined);
    const result = await deleteTemplate(id);
    if (result.ok) {
      setFinished({ kind: "cancelled" });
      setDialog(null);
    } else {
      setError(result.code ?? "UNKNOWN");
    }
    setBusy(false);
  }

  async function retry() {
    setBusy(true);
    setError(undefined);
    const result = await retryAnalysis(id);
    if (result.ok) {
      setReview({ id, status: "analyzing", note: null, tree: null });
      setAttempt((n) => n + 1);
    } else {
      setError(result.code ?? "UNKNOWN");
    }
    setBusy(false);
  }

  return (
    <TemplateReviewView
      id={id}
      review={review}
      problem={problem}
      choices={choices}
      dialog={dialog}
      busy={busy}
      error={error}
      finished={finished}
      selected={selected}
      preview={missing === null ? "with" : "without"}
      previewBody={previewBody}
      onSelect={setSelected}
      onPreview={setPreview}
      onReset={() => setEdited(null)}
      onChooseField={(key, value) =>
        choose(key, {
          ...choices,
          fields: { ...choices.fields, [key]: value },
        })
      }
      onChooseSection={(key, value) =>
        choose(key, {
          ...choices,
          sections: { ...choices.sections, [key]: value },
        })
      }
      onDialog={(next) => {
        setDialog(next);
        setError(undefined);
      }}
      onConfirm={confirm}
      onCancel={cancel}
      onRetry={retry}
    />
  );
}
