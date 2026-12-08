/**
 * The versions table's calls to the web app's routes. Runs in the browser, so no server-only
 * code here. Every call answers with a result, never a thrown error.
 */
import type { TemplateVersion } from "./templates";

type Fetch = (url: string, init: RequestInit) => Promise<Response>;

type Failed = { ok: false; code: string | undefined };

const codeOf = (body: unknown): string | undefined =>
  typeof (body as { code?: unknown } | undefined)?.code === "string"
    ? (body as { code: string }).code
    : undefined;

export async function fetchVersions(
  fetchImpl: Fetch = fetch,
): Promise<{ ok: true; versions: TemplateVersion[] } | Failed> {
  try {
    const response = await fetchImpl("/api/templates", { cache: "no-store" });
    const body = await response.json().catch(() => undefined);
    if (response.ok && Array.isArray(body)) return { ok: true, versions: body };
    return { ok: false, code: codeOf(body) };
  } catch {
    return { ok: false, code: undefined };
  }
}

export async function activateTemplate(
  id: string,
  fetchImpl: Fetch = fetch,
): Promise<{ ok: true } | Failed> {
  try {
    const response = await fetchImpl(`/api/templates/${id}/activate`, {
      method: "POST",
    });
    if (response.ok) return { ok: true };
    return {
      ok: false,
      code: codeOf(await response.json().catch(() => undefined)),
    };
  } catch {
    return { ok: false, code: undefined };
  }
}
