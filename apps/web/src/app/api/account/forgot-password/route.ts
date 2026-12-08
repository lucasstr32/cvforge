/** Public: asks the API to email a reset link. The answer is the same for every address. */
import { forwardPublic } from "../../../../lib/public-proxy";

export const POST = (request: Request) =>
  forwardPublic(request, "/auth/forgot-password", ["email"]);
