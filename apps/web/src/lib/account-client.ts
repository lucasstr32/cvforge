/**
 * Browser side of the public account forms: post to our own route handlers, turn an error code
 * into a text, and take the one-time link value out of the address bar.
 */
export type AccountResult = { ok: true } | { ok: false; code: string };

export async function postAccount(
  route: "setup" | "forgot-password" | "set-password",
  body: Record<string, string>,
  fetchImpl: typeof fetch = fetch,
): Promise<AccountResult> {
  try {
    const response = await fetchImpl(`/api/account/${route}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (response.ok) return { ok: true };
    const answer = await response.json().catch(() => undefined);
    return {
      ok: false,
      code: typeof answer?.code === "string" ? answer.code : "UNKNOWN",
    };
  } catch {
    return { ok: false, code: "UNKNOWN" };
  }
}

const MESSAGES: Record<string, string> = {
  SETUP_CODE_INVALID: "The setup code is not correct.",
  SETUP_CLOSED:
    "Setup is already done. Sign in, or ask a Manager for an invitation.",
  ACCOUNT_EXISTS: "An account with this email address already exists.",
  INVALID_EMAIL: "Enter a valid email address.",
  INVALID_LINK: "This link no longer works. Ask for a new one.",
  WEAK_PASSWORD:
    "Choose a password of 8 to 128 characters. It must not be your email address, a common password or a simple pattern such as 12345678.",
  EMAIL_NOT_SENT: "The email could not be sent. Please try again later.",
  ACCOUNT_NOT_FOUND: "We couldn't find that account. Reload the page.",
  OWN_ACCOUNT: "You can't change or delete your own account.",
  LAST_MANAGER:
    "There must always be one active Manager. Make someone else a Manager first.",
  FORBIDDEN: "Your role doesn't allow this action.",
  RATE_LIMITED:
    "You're doing that too often. Please wait a few minutes and try again.",
};

export function accountMessage(code: string): string {
  return MESSAGES[code] ?? "Something went wrong. Please try again.";
}

/**
 * Reads the `token` value after the `#` (the link is `/set-password#token=<value>`) and removes it from the address bar, so it is not left in
 * the browser history or read off the screen. The fragment never goes to a server.
 */
export function takeFragmentToken(
  location: { hash: string; pathname: string; search: string },
  history: { replaceState: (data: null, unused: string, url: string) => void },
): string {
  const token = new URLSearchParams(location.hash.slice(1)).get("token") ?? "";
  if (location.hash)
    history.replaceState(null, "", location.pathname + location.search);
  return token;
}
