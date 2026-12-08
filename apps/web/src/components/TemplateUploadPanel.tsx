"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { uploadTemplate } from "../lib/template-upload";
import { TemplateUploadView } from "./TemplateUploadView";

/**
 * Holds the upload state. When the file is accepted the Manager goes to the review page, which
 * shows the analysis while it runs. The form stays locked until that page shows, so a file
 * cannot be sent twice, and it is released when this page is left.
 */
export function TemplateUploadPanel() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  // Next keeps a page the user left, hidden and with its state. Its effects are cleaned up
  // when it is hidden, so the lock is released then and the form is ready on the way back.
  useEffect(() => () => setBusy(false), []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const file = new FormData(event.currentTarget).get("file");
    if (!(file instanceof File) || file.size === 0) return;
    setBusy(true);
    setError(undefined);
    const result = await uploadTemplate(file);
    if (result.ok) {
      router.push(`/templates/${result.id}`);
      return; // stay "busy" until the new page shows, so it cannot be sent twice
    }
    setError(result.code ?? "UNKNOWN");
    setBusy(false);
  }

  return <TemplateUploadView busy={busy} error={error} onSubmit={onSubmit} />;
}
