/** Stops a report that is being made. The id is the report's, so an old click cannot stop a newer report. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";

export async function POST(
  _request: NextRequest,
  ctx: RouteContext<"/api/reports/[id]/stop">,
) {
  const { id } = await ctx.params;
  return forwardJsonForId(id, (reportId) => `/reports/${reportId}/stop`, {
    method: "POST",
  });
}
