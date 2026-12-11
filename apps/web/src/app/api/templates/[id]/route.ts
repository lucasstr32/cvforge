/**
 * Deletes a template that is not in use, or changes its name and description. Managers only:
 * the API checks.
 */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../lib/api-proxy";
import { smallJsonBody } from "../../../../lib/small-body";

export async function DELETE(
  _request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(id, (templateId) => `/templates/${templateId}`, {
    method: "DELETE",
  });
}

export async function PATCH(
  request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]">,
) {
  const { id } = await ctx.params;
  const init = await smallJsonBody(request, "PATCH");
  if (init instanceof Response) return init;
  return forwardJsonForId(id, (templateId) => `/templates/${templateId}`, init);
}
