/**
 * The candidate and position actions' calls to the web app's routes: generate again (one report,
 * or every outdated one of a position), stop a report, upload an updated CV, and delete a
 * candidate or a position. Runs in the browser, so no server-only code here. Every call answers with a result,
 * never a thrown error; a failure carries a code only.
 */
import { checkFile } from "./upload-rules";

type Fetch = (url: string, init: RequestInit) => Promise<Response>;

export type ActionResult =
  { ok: true } | { ok: false; code: string | undefined };

const codeOf = (body: unknown): string | undefined =>
  typeof (body as { code?: unknown } | undefined)?.code === "string"
    ? (body as { code: string }).code
    : undefined;

async function send(
  url: string,
  init: RequestInit,
  fetchImpl: Fetch,
): Promise<ActionResult> {
  try {
    const response = await fetchImpl(url, { method: "POST", ...init }); // DELETE passes its own
    if (response.ok) return { ok: true };
    return {
      ok: false,
      code: codeOf(await response.json().catch(() => undefined)),
    };
  } catch {
    return { ok: false, code: undefined };
  }
}

export function regenerateReport(
  candidateId: string,
  fetchImpl: Fetch = fetch,
): Promise<ActionResult> {
  return send(`/api/candidates/${candidateId}/regenerate`, {}, fetchImpl);
}

/** Stops a report that is being made. It takes the report's id, not the candidate's. */
export function stopReport(
  reportId: string,
  fetchImpl: Fetch = fetch,
): Promise<ActionResult> {
  return send(`/api/reports/${reportId}/stop`, {}, fetchImpl);
}

/** Every report of the position that shows as Outdated. The API decides which they are. */
export function regenerateOutdated(
  positionId: string,
  fetchImpl: Fetch = fetch,
): Promise<ActionResult> {
  return send(
    `/api/positions/${positionId}/regenerate-outdated`,
    {},
    fetchImpl,
  );
}

/** The type and size are checked here first, to save a round trip; the API checks again. */
export async function uploadUpdatedCv(
  candidateId: string,
  file: File,
  fetchImpl: Fetch = fetch,
): Promise<ActionResult> {
  const code = checkFile(file);
  if (code !== undefined) return { ok: false, code };
  const form = new FormData();
  form.append("files", file);
  return send(
    `/api/candidates/${candidateId}/uploads`,
    { body: form },
    fetchImpl,
  );
}

export function deleteCandidate(
  candidateId: string,
  fetchImpl: Fetch = fetch,
): Promise<ActionResult> {
  return send(
    `/api/candidates/${candidateId}`,
    { method: "DELETE" },
    fetchImpl,
  );
}

export function deletePosition(
  positionId: string,
  fetchImpl: Fetch = fetch,
): Promise<ActionResult> {
  return send(`/api/positions/${positionId}`, { method: "DELETE" }, fetchImpl);
}
