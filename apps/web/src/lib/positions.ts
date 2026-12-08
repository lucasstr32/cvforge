/**
 * The positions calls to the API, and the messages shown for its error codes.
 * Server side only: `apiFetch` adds the user's token (see api.ts).
 */
import "server-only";
import { redirect } from "next/navigation";
import { apiFetch } from "./api";
import type { CandidateRow } from "./candidates";

export type Position = {
  id: string;
  job_title: string;
  hiring_company: string;
  created_at: string;
};

export type PositionDetail = Position & {
  candidates: CandidateRow[];
};

/** What the calls need from `apiFetch`, so a test can pass a fake. */
export type FetchApi = (path: string, init?: RequestInit) => Promise<Response>;

const GENERIC_MESSAGE = "Something went wrong. Please try again.";

// Only the codes this page can show. Anything else, including text typed into the address
// bar, gets the generic message, so the page never prints what it was handed.
const MESSAGES: Record<string, string> = {
  INVALID_INPUT:
    "Enter a job title and a hiring company, each up to 200 characters.",
};

export function errorMessage(code: string | undefined): string {
  return (code !== undefined && MESSAGES[code]) || GENERIC_MESSAGE;
}

/**
 * A 401 means the API has ended the session (a reset, a block, a sign-out elsewhere): go to
 * sign in, where the form shows. `redirect` throws, so call this outside any try block.
 */
function endIfSignedOut(response: Response) {
  if (response.status === 401) redirect("/signin");
}

export async function listPositions(
  fetchApi: FetchApi = apiFetch,
): Promise<Position[]> {
  const response = await fetchApi("/positions");
  endIfSignedOut(response);
  // The message never holds the response: it could carry personal data.
  if (!response.ok) throw new Error("could not load the positions");
  return response.json();
}

export type CreateResult =
  { ok: true; id: string } | { ok: false; code: string | undefined };

export async function createPosition(
  fetchApi: FetchApi,
  input: { jobTitle: string; hiringCompany: string },
): Promise<CreateResult> {
  const response = await fetchApi("/positions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      job_title: input.jobTitle,
      hiring_company: input.hiringCompany,
    }),
  });
  endIfSignedOut(response);
  if (response.ok) return { ok: true, id: (await response.json()).id };
  const body = await response.json().catch(() => undefined);
  return {
    ok: false,
    code: typeof body?.code === "string" ? body.code : undefined,
  };
}

/** The position with its candidates, or undefined if there is no such position. */
export async function getPosition(
  fetchApi: FetchApi,
  id: string,
): Promise<PositionDetail | undefined> {
  const response = await fetchApi(`/positions/${encodeURIComponent(id)}`);
  endIfSignedOut(response);
  if (response.status === 404) return undefined;
  if (!response.ok) throw new Error("could not load the position");
  return response.json();
}
