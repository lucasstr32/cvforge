"use client";

import { useEffect, useState } from "react";
import {
  activateTemplate,
  fetchVersions,
} from "../lib/template-versions-client";
import type { TemplateVersion } from "../lib/templates";
import { TemplateVersionsView } from "./TemplateVersionsView";

/** Holds the versions state: the list, the open dialog and the result of a switch. */
export function TemplateVersionsPanel() {
  const [versions, setVersions] = useState<TemplateVersion[] | null>(null);
  const [problem, setProblem] = useState<string>();
  const [asking, setAsking] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [activated, setActivated] = useState<number | null>(null);
  // Counts up to ask for the list again after a switch.
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let stopped = false;
    void fetchVersions().then((result) => {
      if (stopped) return;
      if (result.ok) setVersions(result.versions);
      else setProblem(result.code ?? "UNKNOWN");
    });
    return () => {
      stopped = true;
    };
  }, [reload]);

  async function activate() {
    if (asking === null) return;
    const number = versions?.find((v) => v.id === asking)?.number ?? null;
    setBusy(true);
    setError(undefined);
    const result = await activateTemplate(asking);
    if (result.ok) {
      setAsking(null);
      setActivated(number);
      setReload((n) => n + 1);
    } else {
      setError(result.code ?? "UNKNOWN");
    }
    setBusy(false);
  }

  return (
    <TemplateVersionsView
      versions={versions}
      problem={problem}
      asking={asking}
      busy={busy}
      error={error}
      activated={activated}
      onAsk={(id) => {
        setAsking(id);
        setError(undefined);
        setActivated(null);
      }}
      onActivate={activate}
    />
  );
}
