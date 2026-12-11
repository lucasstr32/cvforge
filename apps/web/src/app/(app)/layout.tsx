import { Suspense, type ReactNode } from "react";
import { NavPlaceholder } from "../../components/Nav";
import { SessionNav } from "@/components/SessionNav";
import styles from "./layout.module.css";

/**
 * The layout of the signed-in pages (Positions, Templates, Accounts): the sidebar, then the
 * page. `(app)` is a route group, so it adds nothing to the URLs.
 */
export default function SignedInLayout({ children }: { children: ReactNode }) {
  return (
    <div className={styles.shell}>
      {/* The session is read at request time, so the sidebar streams in behind a boundary. */}
      <Suspense fallback={<NavPlaceholder />}>
        <SessionNav />
      </Suspense>
      <div className={styles.content}>{children}</div>
    </div>
  );
}
