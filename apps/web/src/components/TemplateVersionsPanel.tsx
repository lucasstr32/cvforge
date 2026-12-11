"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { retryAnalysis } from "../lib/template-review-client";
import {
  activateTemplate,
  deleteTemplate,
  fetchVersions,
  stopTemplate,
  watchVersions,
} from "../lib/template-versions-client";
import { STOPPED, templateRef, type TemplateVersion } from "../lib/templates";
import {
  TemplateVersionsView,
  type Asking,
  type Failure,
} from "./TemplateVersionsView";

/** The first letter in capitals, to start a sentence with a template's name. */
const capital = (text: string) => `${text[0].toUpperCase()}${text.slice(1)}`;

/**
 * Holds the list of templates, kept current while one is being analysed, the open dialog, and
 * the result of a switch, a deletion or a stop. Names and descriptions are changed on a
 * template's own page.
 */
export function TemplateVersionsPanel() {
  const router = useRouter();
  const [versions, setVersions] = useState<TemplateVersion[] | null>(null);
  const [problem, setProblem] = useState<string>();
  const [asking, setAsking] = useState<Asking | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [done, setDone] = useState<string>();
  const [failure, setFailure] = useState<Failure>();
  // Counts up to ask for the list again after a change.
  const [reload, setReload] = useState(0);

  useEffect(
    () => watchVersions(fetchVersions, setVersions, setProblem),
    [reload],
  );

  // Next keeps a page the user left, hidden and with its state, and runs this cleanup then.
  // An open dialog, what was typed in it and the messages belong to that visit only.
  useEffect(
    () => () => {
      setAsking(null);
      setError(undefined);
      setDone(undefined);
      setFailure(undefined);
    },
    [],
  );

  /** Changes one version in the list at once; the next answer of the server replaces it. */
  function patch(id: string, changes: Partial<TemplateVersion>) {
    setVersions(
      (list) =>
        list?.map((v) => (v.id === id ? { ...v, ...changes } : v)) ?? null,
    );
  }

  async function confirm() {
    if (asking === null) return;
    const chosen = versions?.find((v) => v.id === asking.id);
    const name = chosen ? capital(templateRef(chosen)) : "The template";
    const deleting = asking.action === "delete";
    setBusy(true);
    setError(undefined);
    const result = await (deleting ? deleteTemplate : activateTemplate)(
      asking.id,
    );
    if (result.ok) {
      setAsking(null);
      setDone(`${name} ${deleting ? "was deleted" : "is now in use"}.`);
      setReload((n) => n + 1);
    } else {
      setError(result.code ?? "UNKNOWN");
    }
    setBusy(false);
  }

  /** Stop or start again: there is no dialog, so a refusal is told in a toast. */
  async function change(id: string, stop: boolean) {
    const chosen = versions?.find((v) => v.id === id);
    const name = chosen ? capital(templateRef(chosen)) : "The template";
    setBusy(true);
    setFailure(undefined);
    setDone(undefined);
    const result = await (stop ? stopTemplate : retryAnalysis)(id);
    if (result.ok) {
      patch(
        id,
        stop
          ? { status: "failed", note: STOPPED }
          : { status: "analyzing", note: null },
      );
      setDone(
        stop
          ? `${name} was stopped. You can start it again.`
          : `${name} is being analysed again.`,
      );
    } else {
      setFailure({ id, code: result.code ?? "UNKNOWN", stop });
    }
    // Success or not, the server knows the truth. Asking again also restarts the polling.
    setReload((n) => n + 1);
    setBusy(false);
  }

  const dismissDone = useCallback(() => setDone(undefined), []);
  const dismissFailure = useCallback(() => setFailure(undefined), []);

  return (
    <TemplateVersionsView
      versions={versions}
      problem={problem}
      asking={asking}
      busy={busy}
      error={error}
      done={done}
      failure={failure}
      onAsk={(next) => {
        setAsking(next);
        setError(undefined);
        setDone(undefined);
        setFailure(undefined);
      }}
      onDetails={(id) => router.push(`/templates/${id}`)}
      onConfirm={confirm}
      onStop={(id) => void change(id, true)}
      onStartAgain={(id) => void change(id, false)}
      onDismissDone={dismissDone}
      onDismissFailure={dismissFailure}
    />
  );
}
