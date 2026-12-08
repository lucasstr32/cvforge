/**
 * Lists the template versions, and passes one template upload from the browser to the API with
 * the user's token. The token stays on the server. A template is at most 5 MB (the API checks
 * again). This handler refuses anything bigger itself, because the proxy would silently cut it
 * short instead.
 */
import type { NextRequest } from "next/server";
import { forwardJson } from "../../../lib/api-proxy";
import { MAX_TEMPLATE_BYTES } from "../../../lib/templates";

// One file plus the multipart framing.
const MAX_BODY_BYTES = MAX_TEMPLATE_BYTES + 64 * 1024;

const refuse = (status: number, code: string) =>
  Response.json({ code }, { status });

export async function GET() {
  return forwardJson("/templates");
}

export async function POST(request: NextRequest) {
  const contentType = request.headers.get("content-type") ?? "";
  if (!contentType.startsWith("multipart/form-data")) {
    return refuse(400, "INVALID_INPUT");
  }
  const declared = Number(request.headers.get("content-length"));
  if (declared > MAX_BODY_BYTES) return refuse(413, "REQUEST_TOO_LARGE");

  // Counted again after reading: the header alone is not proof of the size.
  const body = await request.arrayBuffer();
  if (body.byteLength > MAX_BODY_BYTES) return refuse(413, "REQUEST_TOO_LARGE");

  return forwardJson("/templates", {
    method: "POST",
    headers: { "Content-Type": contentType },
    body,
  });
}
