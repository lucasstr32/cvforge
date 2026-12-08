/** Cancels a template that is not in use. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function POST(
  _request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]/cancel">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(
    id,
    (templateId) => `/templates/${templateId}/cancel`,
    {
      method: "POST",
    },
  );
}
