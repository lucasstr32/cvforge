/** Asks the API to generate a candidate's report again. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function POST(
  _request: NextRequest,
  ctx: RouteContext<"/api/candidates/[id]/regenerate">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(
    id,
    (candidateId) => `/candidates/${candidateId}/regenerate`,
    { method: "POST" },
  );
}
