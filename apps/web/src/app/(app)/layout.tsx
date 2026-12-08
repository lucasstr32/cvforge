import { Suspense, type ReactNode } from "react";
import { SessionNav } from "@/components/SessionNav";

/**
 * The layout of the signed-in pages (Positions, Templates, Accounts): the top bar, then the
 * page. `(app)` is a route group, so it adds nothing to the URLs.
 */
export default function SignedInLayout({ children }: { children: ReactNode }) {
  return (
    <>
      {/* The session is read at request time, so the bar streams in behind a boundary. */}
      <Suspense fallback={null}>
        <SessionNav />
      </Suspense>
      {children}
    </>
  );
}
