/** Manager only (the API enforces it): block an account. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function POST(
  _request: NextRequest,
  ctx: RouteContext<"/api/accounts/[id]/block">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(id, (accountId) => `/accounts/${accountId}/block`, {
    method: "POST",
  });
}
