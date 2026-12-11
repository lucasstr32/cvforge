"use client";

import { useCallback, useEffect, useState } from "react";
import {
  activateTemplate,
  deleteTemplate,
  fetchVersions,
  watchVersions,
} from "../lib/template-versions-client";
import type { TemplateVersion } from "../lib/templates";
import { TemplateVersionsView, type Asking } from "./TemplateVersionsView";

/**
 * Holds the list of templates, kept current while one is being analysed, the open dialog, and
 * the result of a switch or a deletion.
 */
export function TemplateVersionsPanel() {
  const [versions, setVersions] = useState<TemplateVersion[] | null>(null);
  const [problem, setProblem] = useState<string>();
  const [asking, setAsking] = useState<Asking | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [done, setDone] = useState<string>();
  // Counts up to ask for the list again after a change.
  const [reload, setReload] = useState(0);

  useEffect(
    () => watchVersions(fetchVersions, setVersions, setProblem),
    [reload],
  );

  async function confirm() {
    if (asking === null) return;
    const number = versions?.find((v) => v.id === asking.id)?.number ?? null;
    const name = number === null ? "The template" : `Version ${number}`;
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

  const dismissDone = useCallback(() => setDone(undefined), []);

  return (
    <TemplateVersionsView
      versions={versions}
      problem={problem}
      asking={asking}
      busy={busy}
      error={error}
      done={done}
      onAsk={(next) => {
        setAsking(next);
        setError(undefined);
        setDone(undefined);
      }}
      onConfirm={confirm}
      onDismissDone={dismissDone}
    />
  );
}
