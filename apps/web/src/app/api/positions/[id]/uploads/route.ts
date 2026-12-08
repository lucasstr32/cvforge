/** Passes the CVs of a position from the browser to the API (see upload-proxy). */
import type { NextRequest } from "next/server";
import { forwardCvUpload } from "../../../../../lib/upload-proxy";

export async function POST(
  request: NextRequest,
  ctx: RouteContext<"/api/positions/[id]/uploads">,
) {
  const { id } = await ctx.params;
  return forwardCvUpload(
    request,
    id,
    (positionId) => `/positions/${positionId}/cvs`,
    202,
  );
}
