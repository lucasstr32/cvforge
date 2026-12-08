/** Manager only (the API enforces it): unblock an account. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function POST(
  _request: NextRequest,
  ctx: RouteContext<"/api/accounts/[id]/unblock">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(id, (accountId) => `/accounts/${accountId}/unblock`, {
    method: "POST",
  });
}
