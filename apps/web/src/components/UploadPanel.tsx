"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { planBatch, uploadAll, type UploadItem } from "../lib/upload-client";
import { UploadView } from "./UploadView";

/**
 * Holds the upload state. Files are sent one request each; when all are done the page
 * is refreshed, so the candidate table shows the new rows.
 */
export function UploadPanel({ positionId }: { positionId: string }) {
  const router = useRouter();
  const [items, setItems] = useState<UploadItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);

  async function onFiles(files: File[]) {
    if (files.length === 0) return;
    const plan = planBatch(files);
    setItems(plan);
    setBusy(true);
    try {
      await uploadAll(files, plan, positionId, (index, change) =>
        setItems((current) =>
          current.map((item, i) =>
            i === index ? { ...item, ...change } : item,
          ),
        ),
      );
    } finally {
      setBusy(false);
      router.refresh();
    }
  }

  return (
    <UploadView
      items={items}
      busy={busy}
      dragging={dragging}
      onFiles={onFiles}
      onDraggingChange={setDragging}
    />
  );
}
