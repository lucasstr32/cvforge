/** Retries the analysis of a template whose analysis failed. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function POST(
  _request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]/retry">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(
    id,
    (templateId) => `/templates/${templateId}/retry`,
    {
      method: "POST",
    },
  );
}
