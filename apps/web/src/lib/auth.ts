/**
 * Auth.js configuration.
 *
 * Auth.js reads AUTH_SECRET and AUTH_URL from the environment by its own names. This file never
 * holds or prints a value.
 *
 * `authMode` decides at startup what is offered, and throws on a bad value, so a deployment
 * cannot start with the wrong sign-in:
 * - password (default): the email and password form. The API checks the password and signs the
 *   access token; Auth.js keeps it in the encrypted session cookie.
 * - dev (AUTH_MODE=dev): a local role picker. Only when ENV is local or test.
 */
import NextAuth from "next-auth";
import Credentials from "next-auth/providers/credentials";
import { isAuthorized, jwtCallback, sessionCallback } from "./auth-callbacks";
import { BlockedSignin } from "./credentials-failure";
import { authMode, authorizeDev } from "./dev-auth";
import { AccountBlockedError, authorizePassword } from "./password-auth";

const SESSION_MAX_AGE_SECONDS = 8 * 60 * 60;

const now = () => Math.floor(Date.now() / 1000);
export const signInChoice = authMode(process.env);

const devProvider = Credentials({
  id: "dev",
  name: "Dev sign-in",
  credentials: { role: {} },
  authorize: (credentials) => authorizeDev(credentials, process.env, now()),
});

const passwordProvider = Credentials({
  id: "password",
  name: "Email and password",
  credentials: { email: {}, password: {} },
  authorize: async (credentials) => {
    try {
      return await authorizePassword(credentials, {
        apiUrl: process.env.API_URL ?? "",
        fetch,
        now: now(),
      });
    } catch (error) {
      // Auth.js shows only its own sign-in errors, so the blocked case is turned into one.
      if (error instanceof AccountBlockedError) throw new BlockedSignin();
      throw error;
    }
  },
});

export const { handlers, auth, signIn, signOut } = NextAuth({
  providers: [signInChoice === "dev" ? devProvider : passwordProvider],
  pages: { signIn: "/signin" },
  session: { strategy: "jwt", maxAge: SESSION_MAX_AGE_SECONDS },
  callbacks: {
    jwt: ({ token, user }) => jwtCallback({ token, user }, now()),
    session: ({ session, token }) => ({
      ...session,
      ...sessionCallback({ session, token }),
    }),
    authorized: ({ auth }) => isAuthorized(auth),
  },
});
