"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { uploadTemplate } from "../lib/template-upload";
import { TemplateUploadView } from "./TemplateUploadView";

/**
 * Holds the upload state. When the file is accepted the Manager goes to the review page, which
 * shows the analysis while it runs. A Manager who left this page meanwhile stays where they
 * are: the upload ends by itself and the template is in the list. The form stays locked until
 * the upload ends, so a file cannot be sent twice.
 */
export function TemplateUploadPanel() {
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const showing = useRef(true);
  const upload = useRef<"none" | "sending" | "sent">("none");

  /** Ready for the next file. */
  function release() {
    if (upload.current === "sent") setFile(null);
    upload.current = "none";
    setBusy(false);
  }

  // Next keeps a page the user left, hidden and with its state. Its effects are cleaned up
  // when it is hidden and run again when it is back.
  useEffect(() => {
    showing.current = true;
    return () => {
      showing.current = false;
      if (upload.current !== "sending") release();
    };
  }, []);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || file === null || file.size === 0) return;
    setBusy(true);
    setError(undefined);
    upload.current = "sending";
    const result = await uploadTemplate(file);
    upload.current = result.ok ? "sent" : "none";
    if (result.ok && showing.current) {
      router.push(`/templates/${result.id}`);
      return; // locked until the new page shows
    }
    if (!result.ok) setError(result.code ?? "UNKNOWN");
    release();
  }

  return (
    <TemplateUploadView
      busy={busy}
      fileName={file?.name}
      error={error}
      onFiles={(files) => {
        setFile(files[0] ?? null);
        setError(undefined);
      }}
      onSubmit={onSubmit}
    />
  );
}
