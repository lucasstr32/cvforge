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

async function post(url: string, body?: object, fetchImpl: Fetch = fetch) {
  try {
    const response = await fetchImpl(url, {
      method: "POST",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    if (response.ok) return { ok: true } as const;
    return {
      ok: false,
      code: codeOf(await response.json().catch(() => undefined)),
    } as Failed;
  } catch {
    return { ok: false, code: undefined } as Failed;
  }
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
