/**
 * Sends the chosen CVs to the web app's upload route, one file per request, a few at a time
 *. One file per request keeps every body far below the proxy's buffer limit. Runs in the
 * browser, so no server-only code here.
 */
import { MAX_FILES_PER_BATCH, checkFile, type FileInfo } from "./upload-rules";

export type UploadItem = {
  /** Only for the screen. It is the file's name, so it is never sent to a log. */
  name: string;
  state: "queued" | "uploading" | "accepted" | "rejected";
  code?: string;
};

type Fetch = (url: string, init: RequestInit) => Promise<Response>;

const PARALLEL_UPLOADS = 3;

/** The first rows of a batch are checked in the browser; the rest are over the limit. */
export function planBatch(files: FileInfo[]): UploadItem[] {
  return files.map((file, index) => {
    const code =
      index >= MAX_FILES_PER_BATCH ? "TOO_MANY_FILES" : checkFile(file);
    return code
      ? { name: file.name, state: "rejected", code }
      : { name: file.name, state: "queued" };
  });
}

/** One file, one request. The answer is the file's own state, never a thrown error. */
export async function uploadFile(
  file: File,
  positionId: string,
  fetchImpl: Fetch = fetch,
): Promise<Pick<UploadItem, "state" | "code">> {
  const form = new FormData();
  form.append("files", file);
  try {
    const response = await fetchImpl(`/api/positions/${positionId}/uploads`, {
      method: "POST",
      body: form,
    });
    const body = await response.json().catch(() => undefined);
    if (response.status === 202 && body?.accepted?.length === 1) {
      return { state: "accepted" };
    }
    const code = body?.rejected?.[0]?.code ?? body?.code;
    return {
      state: "rejected",
      code: typeof code === "string" ? code : undefined,
    };
  } catch {
    return { state: "rejected" };
  }
}

/**
 * Uploads the queued items, `PARALLEL_UPLOADS` at a time, and reports each change.
 * `files[i]` belongs to `items[i]`; items that are already rejected are skipped.
 */
export async function uploadAll(
  files: File[],
  items: UploadItem[],
  positionId: string,
  onChange: (index: number, change: Partial<UploadItem>) => void,
  fetchImpl: Fetch = fetch,
): Promise<void> {
  const waiting = items.flatMap((item, index) =>
    item.state === "queued" ? [index] : [],
  );
  async function worker() {
    for (
      let index = waiting.shift();
      index !== undefined;
      index = waiting.shift()
    ) {
      onChange(index, { state: "uploading" });
      onChange(index, await uploadFile(files[index], positionId, fetchImpl));
    }
  }
  await Promise.all(
    Array.from({ length: Math.min(PARALLEL_UPLOADS, waiting.length) }, worker),
  );
}
