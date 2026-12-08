import { liveSession } from "@/lib/live-session";
import { signOutAction } from "@/lib/sign-out";
import { shortName } from "../lib/short-name";
import { Nav } from "./Nav";

/**
 * The top bar for the signed-in user. Reading the session happens at request time, so this
 * must render inside a <Suspense> boundary (see the `(app)` layout): that keeps the rest of
 * the page out of the wait.
 */
export async function SessionNav() {
  const user = await liveSession();
  // No bar without a live session. It never redirects: the pages decide where an ended
  // session goes.
  if (!user) return null;
  return (
    <Nav
      name={shortName(user.name || user.email || "Signed in")}
      roles={user.roles}
      signOutAction={signOutAction}
    />
  );
}
