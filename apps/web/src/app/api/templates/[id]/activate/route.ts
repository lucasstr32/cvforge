/** Puts an earlier confirmed template version back in use. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function POST(
  _request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]/activate">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(
    id,
    (templateId) => `/templates/${templateId}/activate`,
    { method: "POST" },
  );
}
