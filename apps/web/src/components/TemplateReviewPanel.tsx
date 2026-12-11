"use client";

import { useEffect, useState } from "react";
import {
  confirmTemplate,
  fetchReview,
  retryAnalysis,
  watchReview,
} from "../lib/template-review-client";
import {
  deleteTemplate,
  editDetails,
  stopTemplate,
} from "../lib/template-versions-client";
import {
  STOPPED,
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
  const [dialog, setDialog] = useState<"confirm" | "cancel" | "details" | null>(
    null,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [finished, setFinished] = useState<Finished>();
  // Bumped after a retry, so polling starts again.
  const [attempt, setAttempt] = useState(0);

  useEffect(
    () => watchReview(() => fetchReview(id), setReview, setProblem),
    [id, attempt],
  );

  // Next keeps a page the user left, hidden and with its state. The message of a finished
  // review is for that moment only: opened again, the page shows the template as it is now.
  useEffect(() => {
    if (finished === undefined) return;
    return () => {
      setFinished(undefined);
      setReview(null);
      setEdited(null);
      setSelected(null);
      setPreview("with");
    };
  }, [finished]);

  // The same for an open dialog, what was typed in it and a message about it: they belong to
  // that visit only.
  useEffect(
    () => () => {
      setDialog(null);
      setError(undefined);
    },
    [],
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
      setReview((now) =>
        now ? { ...now, status: "analyzing", note: null, tree: null } : now,
      );
      setAttempt((n) => n + 1);
    } else {
      setError(result.code ?? "UNKNOWN");
    }
    setBusy(false);
  }

  async function stop() {
    setBusy(true);
    setError(undefined);
    const result = await stopTemplate(id);
    if (result.ok) {
      setReview((now) =>
        now ? { ...now, status: "failed", note: STOPPED, tree: null } : now,
      );
    } else {
      setError(result.code ?? "UNKNOWN");
    }
    // Asking again ends the polling that is running, whose answer may be older than the stop,
    // and shows what the server says now.
    setAttempt((n) => n + 1);
    setBusy(false);
  }

  async function saveDetails(details: { name: string; description: string }) {
    setBusy(true);
    setError(undefined);
    const result = await editDetails(id, details);
    if (result.ok) {
      const { name, description } = result;
      setReview((now) => (now ? { ...now, name, description } : now));
      setDialog(null);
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
      onStop={stop}
      onSaveDetails={saveDetails}
    />
  );
}
