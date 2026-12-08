/**
 * The email and password sign-in. The web app does not check the password itself: it
 * sends the credentials to the API (server to server), which checks them and signs the access
 * token. This module only passes the answer on. It never logs or returns a password, and every
 * refusal looks the same to the caller, except a blocked account, which the API reveals only
 * after the right password.
 */
import { KNOWN_ROLES, type SignInUser } from "./auth-callbacks";

/** The API said the account is blocked (after a correct password). */
export class AccountBlockedError extends Error {
  constructor() {
    super("account blocked");
  }
}

export type PasswordAuthDeps = {
  apiUrl: string;
  fetch: typeof fetch;
  /** Seconds since the epoch. */
  now: number;
};

/** The sign-in check for the password provider. Null means refused, for every reason alike. */
export async function authorizePassword(
  credentials: Partial<Record<string, unknown>> | null | undefined,
  { apiUrl, fetch, now }: PasswordAuthDeps,
): Promise<SignInUser | null> {
  const { email, password } = credentials ?? {};
  if (typeof email !== "string" || typeof password !== "string") return null;

  const response = await fetch(`${apiUrl}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const body: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    if (isRecord(body) && body.code === "ACCOUNT_BLOCKED")
      throw new AccountBlockedError();
    return null;
  }
  return toSignInUser(body, now);
}

function toSignInUser(body: unknown, now: number): SignInUser | null {
  if (!isRecord(body) || !isRecord(body.user)) return null;
  const { access_token: accessToken, expires_in: expiresIn, user } = body;
  const role = KNOWN_ROLES.find((known) => known === user.role);
  if (
    typeof accessToken !== "string" ||
    typeof expiresIn !== "number" ||
    typeof user.id !== "string" ||
    typeof user.email !== "string" ||
    !role
  )
    return null;
  return {
    id: user.id,
    name: user.email,
    email: user.email,
    roles: [role],
    accessToken,
    expiresAt: now + expiresIn,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
