/** Asks the API to delete a candidate with their CV and reports. Managers only: the API checks. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../lib/api-proxy";

export async function DELETE(
  _request: NextRequest,
  ctx: RouteContext<"/api/candidates/[id]">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(id, (candidateId) => `/candidates/${candidateId}`, {
    method: "DELETE",
  });
}
