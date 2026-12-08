/**
 * Passes a JSON call from a public page (setup, forgot password, set password) to the API.
 * These calls have no session, so no token is sent. Only the listed text fields are forwarded,
 * only JSON is accepted (a plain cross-site form cannot send it), and on an error only the code
 * goes back, never the API's own text. The body is never logged.
 */
const refuse = (status: number, code: string) =>
  Response.json({ code }, { status });

export async function forwardPublic(
  request: Request,
  path: string,
  fields: readonly string[],
): Promise<Response> {
  const type = request.headers.get("content-type") ?? "";
  if (!type.toLowerCase().startsWith("application/json"))
    return refuse(415, "UNSUPPORTED_MEDIA_TYPE");

  const body: unknown = await request.json().catch(() => null);
  const payload: Record<string, string> = {};
  for (const field of fields) {
    const value = (body as Record<string, unknown> | null)?.[field];
    if (typeof value !== "string") return refuse(422, "INVALID_REQUEST");
    payload[field] = value;
  }

  const baseUrl = process.env.API_URL;
  if (!baseUrl) throw new Error("API_URL is not set");
  const upstream = await fetch(baseUrl + path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Correlation-ID": crypto.randomUUID(),
    },
    body: JSON.stringify(payload),
  });
  if (upstream.ok) return new Response(null, { status: upstream.status });
  const answer = await upstream.json().catch(() => undefined);
  return refuse(
    upstream.status,
    typeof answer?.code === "string" ? answer.code : "UNKNOWN",
  );
}
