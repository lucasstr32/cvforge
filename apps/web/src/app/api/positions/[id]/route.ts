/** Asks the API to delete a position with all its candidates. Managers only: the API checks. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../lib/api-proxy";

export async function DELETE(
  _request: NextRequest,
  ctx: RouteContext<"/api/positions/[id]">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(id, (positionId) => `/positions/${positionId}`, {
    method: "DELETE",
  });
}
