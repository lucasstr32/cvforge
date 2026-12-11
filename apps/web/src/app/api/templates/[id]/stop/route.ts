/** Stops the analysis of a template that is being analysed. Managers only: the API checks. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function POST(
  _request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]/stop">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(id, (templateId) => `/templates/${templateId}/stop`, {
    method: "POST",
  });
}
