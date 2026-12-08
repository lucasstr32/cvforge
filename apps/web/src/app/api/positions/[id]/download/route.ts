/** The zip of a position's ready reports, passed from the API with the user's token. */
import type { NextRequest } from "next/server";
import { proxyDownload } from "../../../../../lib/download-proxy";

export async function GET(
  _request: NextRequest,
  ctx: RouteContext<"/api/positions/[id]/download">,
) {
  const { id } = await ctx.params;
  return proxyDownload(
    id,
    (positionId) => `/positions/${positionId}/reports.zip`,
  );
}
