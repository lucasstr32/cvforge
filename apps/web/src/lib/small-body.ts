const MAX_BODY_BYTES = 64 * 1024;

/**
 * The body of a request that carries only a Manager's choices, ready to pass on as JSON, or
 * the refusal when it is far bigger than that. The API checks every key and value again.
 */
export async function smallJsonBody(
  request: Request,
): Promise<RequestInit | Response> {
  const body = await request.text();
  if (body.length > MAX_BODY_BYTES) {
    return Response.json({ code: "REQUEST_TOO_LARGE" }, { status: 413 });
  }
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body || undefined,
  };
}
