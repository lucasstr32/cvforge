/**
 * The signed-in user, as the API confirms it now. The cookie alone is not enough: a reset, a
 * block or a sign-out on another device ends the session on the API while the cookie is still
 * valid, so every page that shows or decides on the session asks here. Server side only.
 */
import "server-only";
import { redirect } from "next/navigation";
import { cache } from "react";
import { apiFetch } from "./api";
import { auth } from "./auth";
import { isAuthorized, KNOWN_ROLES, type Role } from "./auth-callbacks";

export type LiveUser = { name: string; email: string; roles: Role[] };

function knownRoles(value: unknown): Role[] {
  if (!Array.isArray(value)) return [];
  return KNOWN_ROLES.filter((role) => value.includes(role));
}

/**
 * The signed-in user, only if the API confirms the session now, else null. One /me call per
 * render, shared by the layout and the page. The roles come from the stored account, not the
 * cookie. Any failure counts as signed out (API down, a timeout, a 5xx): a session is never
 * assumed.
 */
export const liveSession = cache(async (): Promise<LiveUser | null> => {
  const session = await auth();
  if (!isAuthorized(session)) return null; // no cookie, or it has expired: no API call
  try {
    const response = await apiFetch("/me", {
      signal: AbortSignal.timeout(5000),
    });
    if (!response.ok) return null; // 401 (ended, blocked) or any other error answer
    const me = await response.json();
    return {
      name: String(me.display_name || me.email || ""),
      email: String(me.email ?? ""),
      roles: knownRoles(me.roles),
    };
  } catch {
    return null; // nothing is logged: the error could hold request details
  }
});

/** For the Manager pages: an ended session goes to sign in, a Consultant to Positions. */
export async function managerSession(): Promise<LiveUser> {
  const user = await liveSession();
  if (!user) redirect("/signin");
  if (!user.roles.includes("Manager")) redirect("/positions");
  return user;
}
