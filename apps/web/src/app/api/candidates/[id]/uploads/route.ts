/** Passes an updated CV of a candidate from the browser to the API (see upload-proxy). */
import type { NextRequest } from "next/server";
import { forwardCvUpload } from "../../../../../lib/upload-proxy";

// Not `cvs`: the repo's ignore rules block that folder name.
export async function POST(
  request: NextRequest,
  ctx: RouteContext<"/api/candidates/[id]/uploads">,
) {
  const { id } = await ctx.params;
  return forwardCvUpload(
    request,
    id,
    (candidateId) => `/candidates/${candidateId}/cv`,
    200,
  );
}
