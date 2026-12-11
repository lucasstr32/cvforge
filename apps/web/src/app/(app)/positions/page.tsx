import type { Metadata } from "next";
import { PageLoading } from "@/components/ui/PageLoading";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { PositionsView } from "@/components/PositionsView";
import { apiFetch } from "@/lib/api";
import type { CreateFailure } from "@/lib/position-errors";
import { createPosition, listPositions } from "@/lib/positions";

export const metadata: Metadata = { title: "Positions" };

// The API checks the role and the lengths again; this only passes the form on. A failure
// answers with the code and what was typed, so the form keeps it; only the code crosses.
async function createPositionAction(
  _previous: CreateFailure | null,
  formData: FormData,
): Promise<CreateFailure | null> {
  "use server";
  const jobTitle = String(formData.get("jobTitle") ?? "");
  const hiringCompany = String(formData.get("hiringCompany") ?? "");
  const result = await createPosition(apiFetch, { jobTitle, hiringCompany });
  // redirect() throws, so it stays outside any try block.
  if (result.ok) redirect(`/positions/${result.id}`);
  return { code: result.code ?? "UNKNOWN", jobTitle, hiringCompany };
}

export default function PositionsPage() {
  // The list is request data, so it is read behind a boundary.
  return (
    <Suspense fallback={<PageLoading />}>
      <PositionsContent />
    </Suspense>
  );
}

async function PositionsContent() {
  const positions = await listPositions();
  return (
    <PositionsView positions={positions} createAction={createPositionAction} />
  );
}
