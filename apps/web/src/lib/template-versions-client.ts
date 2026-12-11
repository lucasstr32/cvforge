/**
 * The template list's calls to the web app's routes. Runs in the browser, so no server-only
 * code here. Every call answers with a result, never a thrown error.
 */
import { POLL_INTERVAL_MS } from "./template-review-client";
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

async function change(
  url: string,
  method: "POST" | "DELETE",
  fetchImpl: Fetch,
): Promise<{ ok: true } | Failed> {
  try {
    const response = await fetchImpl(url, { method });
    if (response.ok) return { ok: true };
    return {
      ok: false,
      code: codeOf(await response.json().catch(() => undefined)),
    };
  } catch {
    return { ok: false, code: undefined };
  }
}

export const activateTemplate = (id: string, fetchImpl: Fetch = fetch) =>
  change(`/api/templates/${id}/activate`, "POST", fetchImpl);

export const stopTemplate = (id: string, fetchImpl: Fetch = fetch) =>
  change(`/api/templates/${id}/stop`, "POST", fetchImpl);

/** Saves the name and description. Blank text means none; the API trims it and checks the limits. */
export async function editDetails(
  id: string,
  details: { name: string; description: string },
  fetchImpl: Fetch = fetch,
): Promise<
  { ok: true; name: string | null; description: string | null } | Failed
> {
  try {
    const response = await fetchImpl(`/api/templates/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(details),
    });
    const body = await response.json().catch(() => undefined);
    if (!response.ok) return { ok: false, code: codeOf(body) };
    const text = (value: unknown) => (typeof value === "string" ? value : null);
    return {
      ok: true,
      name: text(body?.name),
      description: text(body?.description),
    };
  } catch {
    return { ok: false, code: undefined };
  }
}

export const deleteTemplate = (id: string, fetchImpl: Fetch = fetch) =>
  change(`/api/templates/${id}`, "DELETE", fetchImpl);

/**
 * Gets the list at once, then every few seconds while a template is being analysed. It stops by
 * itself when none is, or when the route refuses. Returns a function that stops it.
 */
export function watchVersions(
  fetchAll: () => Promise<{ ok: true; versions: TemplateVersion[] } | Failed>,
  onUpdate: (versions: TemplateVersion[]) => void,
  onProblem: (code: string) => void,
): () => void {
  let stopped = false;
  let analysing = false;
  let timer: ReturnType<typeof setTimeout> | undefined;

  async function tick() {
    const result = await fetchAll();
    if (stopped) return;
    if (result.ok) {
      analysing = result.versions.some((v) => v.status === "analyzing");
      onUpdate(result.versions);
    } else {
      onProblem(result.code ?? "UNKNOWN");
      if (result.code !== undefined) return;
    }
    if (analysing) timer = setTimeout(tick, POLL_INTERVAL_MS);
  }
  void tick();

  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
