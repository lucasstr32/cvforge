/** Public: asks the API to invite the first Manager. The API checks the setup code. */
import { forwardPublic } from "../../../../lib/public-proxy";

export const POST = (request: Request) =>
  forwardPublic(request, "/auth/setup", ["email", "code"]);
