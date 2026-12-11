import { Spinner } from "../Spinner";

/** What a signed-in page shows while it loads, so navigating never lands on a blank page. */
export function PageLoading() {
  return (
    <main>
      <div aria-live="polite" style={{ minHeight: "6rem" }}>
        <Spinner label="Loading…" />
      </div>
    </main>
  );
}
