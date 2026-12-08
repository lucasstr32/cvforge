/**
 * Passes one CV upload from the browser to the API with the user's token. The token stays on
 * the server. The browser sends one file per request, so a body is a little over 2 MB at
 * most, well under the 10 MB the proxy buffers; this refuses anything bigger itself, because
 * the proxy would silently cut it short instead. Used by the position and candidate routes.
 */
import type { NextRequest } from "next/server";
import { SignInRequiredError, apiFetch } from "./api";
import { MAX_CV_BYTES } from "./upload-rules";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
// One file plus the multipart framing.
const MAX_BODY_BYTES = MAX_CV_BYTES + 64 * 1024;

const refuse = (status: number, code: string) =>
  Response.json({ code }, { status });

/** `apiPath` is built from the id, which must be a UUID: the browser never chooses the path. */
export async function forwardCvUpload(
  request: NextRequest,
  id: string,
  apiPath: (id: string) => string,
  successStatus: number,
): Promise<Response> {
  if (!UUID.test(id)) return refuse(404, "NOT_FOUND");

  const contentType = request.headers.get("content-type") ?? "";
  if (!contentType.startsWith("multipart/form-data")) {
    return refuse(400, "INVALID_INPUT");
  }
  const declared = Number(request.headers.get("content-length"));
  if (declared > MAX_BODY_BYTES) return refuse(413, "REQUEST_TOO_LARGE");

  // Counted again after reading: the header alone is not proof of the size.
  const body = await request.arrayBuffer();
  if (body.byteLength > MAX_BODY_BYTES) return refuse(413, "REQUEST_TOO_LARGE");

  let upstream: Response;
  try {
    upstream = await apiFetch(apiPath(id), {
      method: "POST",
      headers: { "Content-Type": contentType },
      body,
    });
  } catch (error) {
    if (error instanceof SignInRequiredError)
      return refuse(401, "UNAUTHENTICATED");
    throw error;
  }

  const answer = await upstream.json().catch(() => undefined);
  if (upstream.status === successStatus) {
    return Response.json(answer, { status: successStatus });
  }
  // Only a code goes back, never the API's own text.
  const code = typeof answer?.code === "string" ? answer.code : "UNKNOWN";
  return refuse(upstream.status, code);
}
