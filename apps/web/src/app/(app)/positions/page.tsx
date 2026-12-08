import { redirect } from "next/navigation";
import { Suspense } from "react";
import { PositionsView } from "@/components/PositionsView";
import { apiFetch } from "@/lib/api";
import { createPosition, listPositions } from "@/lib/positions";

// The API checks the role and the lengths again; this only passes the form on.
async function createPositionAction(formData: FormData) {
  "use server";
  const result = await createPosition(apiFetch, {
    jobTitle: String(formData.get("jobTitle") ?? ""),
    hiringCompany: String(formData.get("hiringCompany") ?? ""),
  });
  // redirect() throws, so it stays outside any try block.
  if (result.ok) redirect(`/positions/${result.id}`);
  redirect(`/positions?error=${encodeURIComponent(result.code ?? "UNKNOWN")}`);
}

export default function PositionsPage({
  searchParams,
}: PageProps<"/positions">) {
  // The list and the query string are request data, so they are read behind a boundary.
  return (
    <Suspense fallback={null}>
      <PositionsContent searchParams={searchParams} />
    </Suspense>
  );
}

async function PositionsContent({
  searchParams,
}: Pick<PageProps<"/positions">, "searchParams">) {
  const { error } = await searchParams;
  const positions = await listPositions();
  return (
    <PositionsView
      positions={positions}
      error={typeof error === "string" ? error : undefined}
      createAction={createPositionAction}
    />
  );
}
