/** Asks the API to delete a template that is not in use. Managers only: the API checks. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../lib/api-proxy";

export async function DELETE(
  _request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(id, (templateId) => `/templates/${templateId}`, {
    method: "DELETE",
  });
}
