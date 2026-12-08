/** The original file of one template, passed from the API to the browser with the user's token. */
import type { NextRequest } from "next/server";
import { proxyDownload } from "../../../../../lib/download-proxy";

export async function GET(
  _request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]/file">,
) {
  const { id } = await ctx.params;
  return proxyDownload(id, (templateId) => `/templates/${templateId}/file`);
}
