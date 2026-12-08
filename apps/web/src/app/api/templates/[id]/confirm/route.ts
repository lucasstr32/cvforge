/**
 * Confirms a template with the Manager's policy changes. The body is only two small maps, so
 * anything bigger is refused here. The API checks every key and value again.
 */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

const MAX_BODY_BYTES = 64 * 1024;

export async function POST(
  request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]/confirm">,
) {
  const { id } = await ctx.params;
  const body = await request.text();
  if (body.length > MAX_BODY_BYTES) {
    return Response.json({ code: "REQUEST_TOO_LARGE" }, { status: 413 });
  }
  return forwardJsonForId(
    id,
    (templateId) => `/templates/${templateId}/confirm`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body || undefined,
    },
  );
}
