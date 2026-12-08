/**
 * The review page's calls to the web app's routes, and the polling that follows the analysis.
 * Runs in the browser, so no server-only code here. Every call answers with a result, never a
 * thrown error.
 */
import type { TemplateReview, WhenEmpty, WhenMissing } from "./templates";

type Fetch = (url: string, init: RequestInit) => Promise<Response>;

export const POLL_INTERVAL_MS = 3000;

export type ReviewResult =
  | { ok: true; review: TemplateReview }
  | { ok: false; code: string | undefined };

export type PolicyChanges = {
  fields: Record<string, WhenMissing>;
  sections: Record<string, WhenEmpty>;
};

const codeOf = (body: unknown): string | undefined =>
  typeof (body as { code?: unknown } | undefined)?.code === "string"
    ? (body as { code: string }).code
    : undefined;

export async function fetchReview(
  id: string,
  fetchImpl: Fetch = fetch,
): Promise<ReviewResult> {
  try {
    const response = await fetchImpl(`/api/templates/${id}/review`, {
      cache: "no-store",
    });
    const body = await response.json().catch(() => undefined);
    if (response.ok && typeof body?.status === "string") {
      return { ok: true, review: body };
    }
    return { ok: false, code: codeOf(body) };
  } catch {
    return { ok: false, code: undefined };
  }
}

export async function confirmTemplate(
  id: string,
  changes: PolicyChanges,
  fetchImpl: Fetch = fetch,
): Promise<
  { ok: true; number: number | null } | { ok: false; code: string | undefined }
> {
  try {
    const response = await fetchImpl(`/api/templates/${id}/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(changes),
    });
    const body = await response.json().catch(() => undefined);
    if (response.ok) {
      return {
        ok: true,
        number: typeof body?.number === "number" ? body.number : null,
      };
    }
    return { ok: false, code: codeOf(body) };
  } catch {
    return { ok: false, code: undefined };
  }
}

export async function cancelTemplate(
  id: string,
  fetchImpl: Fetch = fetch,
): Promise<{ ok: true } | { ok: false; code: string | undefined }> {
  try {
    const response = await fetchImpl(`/api/templates/${id}/cancel`, {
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

export async function retryAnalysis(
  id: string,
  fetchImpl: Fetch = fetch,
): Promise<{ ok: true } | { ok: false; code: string | undefined }> {
  try {
    const response = await fetchImpl(`/api/templates/${id}/retry`, {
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

/**
 * Asks at once, then every few seconds while the template is being analyzed. It stops by
 * itself when the analysis is over or the route refuses; a request that fails without an answer
 * is simply tried again. Returns a function that stops it.
 */
export function watchReview(
  fetchOne: () => Promise<ReviewResult>,
  onUpdate: (review: TemplateReview) => void,
  onProblem: (code: string) => void,
): () => void {
  let stopped = false;
  let timer: ReturnType<typeof setTimeout> | undefined;

  async function tick() {
    const result = await fetchOne();
    if (stopped) return;
    if (result.ok) {
      onUpdate(result.review);
      if (result.review.status !== "analyzing") return;
    } else if (result.code !== undefined) {
      onProblem(result.code);
      return;
    }
    timer = setTimeout(tick, POLL_INTERVAL_MS);
  }
  void tick();

  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
