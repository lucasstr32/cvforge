/**
 * The server-side client for the API. It adds the user's access token as a bearer header.
 * The token is read from the encrypted session cookie on the server and never reaches the
 * browser, so this module must not be imported from client code (`server-only` enforces it).
 */
import "server-only";

export class SignInRequiredError extends Error {
  constructor() {
    super("sign-in required");
  }
}

export type ApiFetchOptions = {
  baseUrl: string;
  getAccessToken: () => Promise<string | undefined>;
  fetch?: typeof fetch;
};

export function createApiFetch(options: ApiFetchOptions) {
  const fetchImpl = options.fetch ?? fetch;
  return async (path: string, init: RequestInit = {}) => {
    // Only a path on the API: the token must not be sent to any other address.
    if (!path.startsWith("/") || path.startsWith("//")) {
      throw new Error("path must start with a single /");
    }
    const accessToken = await options.getAccessToken();
    if (!accessToken) throw new SignInRequiredError();
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${accessToken}`);
    headers.set("X-Correlation-ID", crypto.randomUUID());
    return fetchImpl(options.baseUrl + path, { ...init, headers });
  };
}

/** The access token in the session cookie, or undefined if signed out or the refresh failed. */
async function accessTokenFromSession() {
  const [{ getToken }, { headers }] = await Promise.all([
    import("next-auth/jwt"),
    import("next/headers"),
  ]);
  const token = await getToken({
    req: { headers: await headers() },
    secret: process.env.AUTH_SECRET,
    secureCookie: process.env.AUTH_URL?.startsWith("https://") ?? false,
  });
  return token && !token.error ? token.accessToken : undefined;
}

export async function apiFetch(path: string, init?: RequestInit) {
  // Wait for a real request first. Without it, Next.js runs a GET handler that reads no request
  // data once at `next build`, where API_URL is unset (and must not be called anyway).
  const { connection } = await import("next/server");
  await connection();
  const baseUrl = process.env.API_URL;
  if (!baseUrl) throw new Error("API_URL is not set");
  return createApiFetch({ baseUrl, getAccessToken: accessTokenFromSession })(
    path,
    init,
  );
}
