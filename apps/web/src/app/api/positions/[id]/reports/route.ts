/**
 * Passes the report statuses of a position from the API to the browser's polling, with the
 * user's token. The token stays on the server. Only ids, statuses and error codes go through.
 */
import type { NextRequest } from "next/server";
import { SignInRequiredError, apiFetch } from "../../../../../lib/api";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const refuse = (status: number, code: string) =>
  Response.json({ code }, { status });

export async function GET(
  _request: NextRequest,
  ctx: RouteContext<"/api/positions/[id]/reports">,
) {
  const { id } = await ctx.params;
  if (!UUID.test(id)) return refuse(404, "NOT_FOUND");

  let upstream: Response;
  try {
    upstream = await apiFetch(`/positions/${id}/reports`);
  } catch (error) {
    if (error instanceof SignInRequiredError)
      return refuse(401, "UNAUTHENTICATED");
    throw error;
  }

  const answer = await upstream.json().catch(() => undefined);
  if (upstream.ok) return Response.json(answer);
  // Only a code goes back, never the API's own text.
  const code = typeof answer?.code === "string" ? answer.code : "UNKNOWN";
  return refuse(upstream.status, code);
}
