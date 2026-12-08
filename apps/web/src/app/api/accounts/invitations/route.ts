/** Manager only (the API enforces it): invites an email address as a Consultant or Manager. */
import { KNOWN_ROLES } from "../../../../lib/auth-callbacks";
import { forwardJson } from "../../../../lib/api-proxy";

const refuse = (status: number, code: string) =>
  Response.json({ code }, { status });

export async function POST(request: Request) {
  const type = request.headers.get("content-type") ?? "";
  if (!type.toLowerCase().startsWith("application/json"))
    return refuse(415, "UNSUPPORTED_MEDIA_TYPE");
  const body: { email?: unknown; role?: unknown } | null = await request
    .json()
    .catch(() => null);
  const role = KNOWN_ROLES.find((known) => known === body?.role);
  if (typeof body?.email !== "string" || !role)
    return refuse(422, "INVALID_REQUEST");
  // Only these two fields go on, whatever else the browser sent.
  return forwardJson("/accounts/invitations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: body.email, role }),
  });
}
