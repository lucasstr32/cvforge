/** The review of one template (progress, failure or the tree), passed from the API. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function GET(
  _request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]/review">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(
    id,
    (templateId) => `/templates/${templateId}/review`,
  );
}
