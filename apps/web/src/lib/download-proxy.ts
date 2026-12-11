/**
 * Streams a file from the API to the browser with the user's token. The token stays on the
 * server. Only the headers that describe the file go through, and on an error only a code goes
 * back, never the API's own text.
 */
import { SignInRequiredError, apiFetch } from "./api";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const FILE_HEADERS = [
  "content-type",
  "content-disposition",
  "x-content-type-options",
  "cache-control",
];

const refuse = (status: number, code: string) =>
  Response.json({ code }, { status });

/** `path` is built from the id, which must be a UUID: the browser never chooses the path. */
export async function proxyDownload(
  id: string,
  path: (id: string) => string,
  init?: RequestInit,
): Promise<Response> {
  if (!UUID.test(id)) return refuse(404, "NOT_FOUND");

  let upstream: Response;
  try {
    upstream = await apiFetch(path(id), init);
  } catch (error) {
    if (error instanceof SignInRequiredError)
      return refuse(401, "UNAUTHENTICATED");
    throw error;
  }

  if (!upstream.ok) {
    const answer = await upstream.json().catch(() => undefined);
    const code = typeof answer?.code === "string" ? answer.code : "UNKNOWN";
    return refuse(upstream.status, code);
  }
  const headers = new Headers();
  for (const name of FILE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  return new Response(upstream.body, { status: 200, headers });
}
