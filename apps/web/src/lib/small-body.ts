const MAX_BODY_BYTES = 64 * 1024;

/**
 * The body of a request that carries only a Manager's choices, ready to pass on as JSON, or
 * the refusal when it is far bigger than that. The API checks every key and value again.
 * The method is POST unless the route passes another.
 */
export async function smallJsonBody(
  request: Request,
  method: "POST" | "PATCH" = "POST",
): Promise<RequestInit | Response> {
  const body = await request.text();
  if (body.length > MAX_BODY_BYTES) {
    return Response.json({ code: "REQUEST_TOO_LARGE" }, { status: 413 });
  }
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: body || undefined,
  };
}
