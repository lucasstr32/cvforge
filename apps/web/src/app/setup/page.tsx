import type { Metadata } from "next";
import Link from "next/link";
import { connection } from "next/server";
import { Suspense } from "react";
import { PublicShell } from "@/components/PublicShell";
import { SetupPanel } from "@/components/SetupPanel";
import { SignedInGate } from "@/components/SignedInGate";

export const metadata: Metadata = { title: "Set up" };

/** True while no active Manager exists. Any failure counts as closed. */
async function setupIsOpen(): Promise<boolean> {
  try {
    const response = await fetch(`${process.env.API_URL}/auth/setup`, {
      cache: "no-store",
    });
    const body: unknown = await response.json();
    return response.ok && (body as { open?: unknown }).open === true;
  } catch {
    return false;
  }
}

export default function SetupPage() {
  // The API is asked per request, so `next build` does not freeze an answer into the image.
  return (
    <Suspense fallback={null}>
      <SignedInGate>
        <SetupContent />
      </SignedInGate>
    </Suspense>
  );
}

async function SetupContent() {
  await connection();
  if (await setupIsOpen()) return <SetupPanel />;
  return (
    <PublicShell>
      <h1>Setup is closed</h1>
      <p className="muted">
        A Manager already exists. Sign in, or ask a Manager for an invitation.
      </p>
      <Link href="/signin" className="buttonLink buttonLinkPrimary">
        Go to sign in
      </Link>
    </PublicShell>
  );
}
