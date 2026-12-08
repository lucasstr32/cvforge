import type { DefaultSession } from "next-auth";
import type { Role } from "../lib/auth-callbacks";

declare module "next-auth" {
  interface Session {
    user: { roles: Role[] } & DefaultSession["user"];
    error?: "SessionExpired";
  }

  // Set by the sign-in providers, and moved into the session token by the jwt callback.
  interface User {
    accessToken?: string;
    /** Seconds since the epoch. */
    expiresAt?: number;
    roles?: Role[];
  }
}

declare module "next-auth/jwt" {
  interface JWT {
    accessToken?: string;
    /** Seconds since the epoch. */
    expiresAt?: number;
    roles?: Role[];
    error?: "SessionExpired";
  }
}
