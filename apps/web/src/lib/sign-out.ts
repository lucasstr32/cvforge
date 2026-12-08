"use server";

import { apiFetch } from "./api";
import { signInChoice, signOut } from "./auth";

/**
 * The one sign-out action. In password mode it first asks the API to end every session of the
 * account, then clears this browser's cookie. The order cannot change: the API token
 * lives only inside the cookie.
 *
 * If the API call fails (network, timeout, no token, any error answer), the cookie is still
 * cleared: leaving this browser must always work. The token then stays valid on the API until
 * it expires, as it did before sign-out reached the API.
 */
export async function signOutAction() {
  if (signInChoice === "password") {
    try {
      await apiFetch("/auth/logout", {
        method: "POST",
        signal: AbortSignal.timeout(5000),
      });
    } catch {
      // Nothing to show or log: the cookie is cleared below either way.
    }
  }
  // Outside the try: Auth.js ends this call by throwing its redirect.
  await signOut({ redirectTo: "/signin" });
}
