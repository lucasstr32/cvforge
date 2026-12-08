/**
 * Public: sets a password with the one-time value from an invitation or reset link. It works
 * the same with or without a session in this browser.
 *
 * The API ends every session of the account whose password changed. If this browser held one
 * of them, its cookie is cleared here. A session of a different account is left alone.
 */
import { apiFetch } from "@/lib/api";
import { signOut } from "@/lib/auth";
import { forwardPublic } from "../../../../lib/public-proxy";

/** True only when the API refuses the session in this browser's cookie. */
async function sessionHasEnded(): Promise<boolean> {
  try {
    const me = await apiFetch("/me", { signal: AbortSignal.timeout(5000) });
    return me.status === 401;
  } catch {
    // No session here, or the API did not answer: nothing is known, so nothing is cleared.
    return false;
  }
}

export async function POST(request: Request) {
  const response = await forwardPublic(request, "/auth/set-password", [
    "token",
    "password",
  ]);
  if (response.ok && (await sessionHasEnded())) {
    await signOut({ redirect: false });
  }
  return response;
}
