import { CredentialsSignin } from "@auth/core/errors";

/** Thrown by the password provider when the API says the account is blocked. */
const BLOCKED_CODE = "account_blocked";

export class BlockedSignin extends CredentialsSignin {
  code = BLOCKED_CODE;
}

/**
 * Why Auth.js refused a sign-in, or null if the error is not a refusal.
 *
 * Inside a server action, Auth.js throws this error instead of redirecting. The sign-in action
 * turns it into a redirect to the sign-in page. Every other error, including the redirect a
 * successful sign-in throws, must still surface, so they give null.
 */
export function signInFailure(error: unknown): "failed" | "blocked" | null {
  // Checked by field, not by class, so a second copy of Auth.js cannot break it.
  if (!(error instanceof Error)) return null;
  const { type, code } = error as { type?: unknown; code?: unknown };
  if (type !== "CredentialsSignin") return null;
  return code === BLOCKED_CODE ? "blocked" : "failed";
}
