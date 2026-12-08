"use client";

import { StatusPageView } from "../components/StatusPageView";

type ErrorPageProps = { error: unknown; retry: () => void };

/** Next's digest names the error in the server log. The error's own text is never shown. */
function digestOf(error: unknown): string | undefined {
  if (typeof error !== "object" || error === null || !("digest" in error)) {
    return undefined;
  }
  return typeof error.digest === "string" ? error.digest : undefined;
}

export default function ErrorPage({ error, retry }: ErrorPageProps) {
  return (
    <StatusPageView
      title="Something went wrong"
      message="This page could not be loaded. Try again, or go back to Positions. If it keeps happening, quote the reference below."
      reference={digestOf(error)}
      onRetry={retry}
    />
  );
}
