import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { liveSession } from "@/lib/live-session";

/**
 * For the sign-in and setup pages: a browser with a live session goes to Positions. There is
 * no loop: a session the API has ended is null here, so the form shows. The forgot-password
 * and set-password pages are not gated and read no session: their links must work for anyone.
 * Reads the session, so the page using it must render this inside a Suspense boundary.
 */
export async function SignedInGate({ children }: { children: ReactNode }) {
  if (await liveSession()) redirect("/positions");
  return children;
}
