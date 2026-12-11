/** Asks the API to generate again every outdated report of a position. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function POST(
  _request: NextRequest,
  ctx: RouteContext<"/api/positions/[id]/regenerate-outdated">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(
    id,
    (positionId) => `/positions/${positionId}/regenerate-outdated`,
    { method: "POST" },
  );
}
