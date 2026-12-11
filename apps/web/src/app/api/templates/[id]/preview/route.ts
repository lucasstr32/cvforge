/** The sample report with the Manager's unsaved choices. It is a POST but saves nothing. */
import type { NextRequest } from "next/server";
import { proxyDownload } from "../../../../../lib/download-proxy";
import { smallJsonBody } from "../../../../../lib/small-body";

export async function POST(
  request: NextRequest,
  ctx: RouteContext<"/api/templates/[id]/preview">,
) {
  const { id } = await ctx.params;
  const init = await smallJsonBody(request);
  if (init instanceof Response) return init;
  return proxyDownload(
    id,
    (templateId) => `/templates/${templateId}/preview.docx`,
    init,
  );
}
