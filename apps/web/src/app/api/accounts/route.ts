/** Manager only (the API enforces it): lists every account. */
import { forwardJson } from "../../../lib/api-proxy";

export async function GET() {
  return forwardJson("/accounts");
}
