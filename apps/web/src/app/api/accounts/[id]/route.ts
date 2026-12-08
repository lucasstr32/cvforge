/** Manager only (the API enforces it): deletes an account; its positions go to the acting Manager. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../lib/api-proxy";

export async function DELETE(
  _request: NextRequest,
  ctx: RouteContext<"/api/accounts/[id]">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(id, (accountId) => `/accounts/${accountId}`, {
    method: "DELETE",
  });
}
