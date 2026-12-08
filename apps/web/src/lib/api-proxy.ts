/**
 * Passes a JSON call from the browser to the API with the user's token. The token stays on the
 * server. On success the API's answer and status go back as they are; on an error only a code
 * goes back, never the API's own text.
 */
import { SignInRequiredError, apiFetch } from "./api";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const refuse = (status: number, code: string) =>
  Response.json({ code }, { status });

export async function forwardJson(
  path: string,
  init?: RequestInit,
): Promise<Response> {
  let upstream: Response;
  try {
    upstream = await apiFetch(path, init);
  } catch (error) {
    if (error instanceof SignInRequiredError)
      return refuse(401, "UNAUTHENTICATED");
    throw error;
  }
  if (upstream.status === 204) return new Response(null, { status: 204 });
  const answer = await upstream.json().catch(() => undefined);
  if (upstream.ok) return Response.json(answer, { status: upstream.status });
  const code = typeof answer?.code === "string" ? answer.code : "UNKNOWN";
  return refuse(upstream.status, code);
}

/** `path` is built from the id, which must be a UUID: the browser never chooses the path. */
export async function forwardJsonForId(
  id: string,
  path: (id: string) => string,
  init?: RequestInit,
): Promise<Response> {
  if (!UUID.test(id)) return refuse(404, "NOT_FOUND");
  return forwardJson(path(id), init);
}
