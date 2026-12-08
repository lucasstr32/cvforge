/**
 * The pure parts of the sign-in flow: token storage, expiry and the session shape.
 *
 * The API access token lives only in the encrypted session cookie. The session the app sees
 * (`sessionCallback`) has the name, email and roles, never a token. There is no refresh: the
 * token and the session last the same 8 hours, then the user signs in again. Time is passed
 * in, so tests need no clock.
 */
import type { JWT } from "next-auth/jwt";

export const KNOWN_ROLES = ["Consultant", "Manager"] as const;
export type Role = (typeof KNOWN_ROLES)[number];

/** What a sign-in (the password form or the dev role picker) hands to Auth.js. */
export type SignInUser = {
  id: string;
  name: string;
  email: string;
  roles: Role[];
  accessToken: string;
  /** Seconds since the epoch. */
  expiresAt: number;
};

/** Runs at sign-in and on every session read. Marks the token expired once its time is up. */
export function jwtCallback(
  {
    token,
    user,
  }: {
    token: JWT;
    user?: Pick<
      Partial<SignInUser>,
      "accessToken" | "expiresAt" | "roles"
    > | null;
  },
  now: number,
): JWT {
  if (user) {
    return {
      ...token,
      accessToken: user.accessToken,
      expiresAt: user.expiresAt,
      roles: user.roles ?? [],
      error: undefined,
    };
  }
  if (token.expiresAt !== undefined && token.expiresAt <= now)
    return { ...token, error: "SessionExpired" };
  return token;
}

export type SessionInput = {
  session: {
    expires: string;
    user?: { name?: string | null; email?: string | null };
  };
  token: JWT;
};

/** What the app (server or browser) can read: no token of any kind. */
export function sessionCallback({ session, token }: SessionInput) {
  return {
    expires: session.expires,
    user: {
      name: token.name ?? session.user?.name ?? null,
      email: token.email ?? session.user?.email ?? null,
      roles: token.roles ?? [],
    },
    error: token.error,
  };
}

/** The proxy lets a request through only for a signed-in user with a working session. */
export function isAuthorized(
  session: { user?: unknown; error?: string } | null | undefined,
) {
  return Boolean(session?.user) && !session?.error;
}
