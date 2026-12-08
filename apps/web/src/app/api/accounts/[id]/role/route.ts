/** Manager only (the API enforces it): changes an account's role to Consultant or Manager. */
import type { NextRequest } from "next/server";
import { forwardJsonForId } from "../../../../../lib/api-proxy";
import { KNOWN_ROLES } from "../../../../../lib/auth-callbacks";

const refuse = (status: number, code: string) =>
  Response.json({ code }, { status });

export async function POST(
  request: NextRequest,
  ctx: RouteContext<"/api/accounts/[id]/role">,
) {
  const { id } = await ctx.params;
  const type = request.headers.get("content-type") ?? "";
  if (!type.toLowerCase().startsWith("application/json"))
    return refuse(415, "UNSUPPORTED_MEDIA_TYPE");
  const body: { role?: unknown } | null = await request
    .json()
    .catch(() => null);
  const role = KNOWN_ROLES.find((known) => known === body?.role);
  if (!role) return refuse(422, "INVALID_REQUEST");
  // Only the role goes on, whatever else the browser sent.
  return forwardJsonForId(id, (accountId) => `/accounts/${accountId}/role`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role }),
  });
}
