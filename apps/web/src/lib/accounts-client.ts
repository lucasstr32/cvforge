/**
 * The Accounts page's calls to the web app's routes. Runs in the browser, so no server-only
 * code here. Every call answers with a result, never a thrown error.
 */
import type { Role } from "./auth-callbacks";

export type Account = {
  id: string;
  email: string;
  role: Role;
  status: "invited" | "active" | "blocked";
  created_at: string | null;
};

type Fetch = (url: string, init?: RequestInit) => Promise<Response>;
type Failed = { ok: false; code: string | undefined };

const codeOf = (body: unknown): string | undefined =>
  typeof (body as { code?: unknown } | undefined)?.code === "string"
    ? (body as { code: string }).code
    : undefined;

async function call(
  method: "POST" | "DELETE",
  url: string,
  body: object | undefined,
  fetchImpl: Fetch = fetch,
) {
  try {
    const response = await fetchImpl(url, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    if (response.ok) return { ok: true as const, response };
    return {
      ok: false,
      code: codeOf(await response.json().catch(() => undefined)),
    } as Failed;
  } catch {
    return { ok: false, code: undefined } as Failed;
  }
}

async function post(url: string, body?: object, fetchImpl?: Fetch) {
  const result = await call("POST", url, body, fetchImpl);
  return result.ok ? ({ ok: true } as const) : result;
}

export async function fetchAccounts(
  fetchImpl: Fetch = fetch,
): Promise<{ ok: true; accounts: Account[] } | Failed> {
  try {
    const response = await fetchImpl("/api/accounts", { cache: "no-store" });
    const body = await response.json().catch(() => undefined);
    if (response.ok && Array.isArray(body)) return { ok: true, accounts: body };
    return { ok: false, code: codeOf(body) };
  } catch {
    return { ok: false, code: undefined };
  }
}

export const inviteAccount = (email: string, role: Role, fetchImpl?: Fetch) =>
  post("/api/accounts/invitations", { email, role }, fetchImpl);

export const setBlocked = (id: string, blocked: boolean, fetchImpl?: Fetch) =>
  post(
    `/api/accounts/${id}/${blocked ? "block" : "unblock"}`,
    undefined,
    fetchImpl,
  );

export const setRole = (id: string, role: Role, fetchImpl?: Fetch) =>
  post(`/api/accounts/${id}/role`, { role }, fetchImpl);

export async function deleteAccount(
  id: string,
  fetchImpl?: Fetch,
): Promise<{ ok: true; positionsReassigned: number } | Failed> {
  const result = await call(
    "DELETE",
    `/api/accounts/${id}`,
    undefined,
    fetchImpl,
  );
  if (!result.ok) return result;
  const body = await result.response.json().catch(() => undefined);
  const count = body?.positions_reassigned;
  return {
    ok: true,
    positionsReassigned: typeof count === "number" ? count : 0,
  };
}
