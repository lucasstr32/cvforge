/** Confirms a template with the Manager's policy changes. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";
import { smallJsonBody } from "../../../../../lib/small-body";

export async function POST(
  request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]/confirm">,
) {
  const { id } = await ctx.params;
  const init = await smallJsonBody(request);
  if (init instanceof Response) return init;
  return forwardJsonForId(
    id,
    (templateId) => `/templates/${templateId}/confirm`,
    init,
  );
}
