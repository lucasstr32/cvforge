import type { Metadata } from "next";
import { PageLoading } from "@/components/ui/PageLoading";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { CandidateList } from "@/components/CandidateList";
import { DeletePositionPanel } from "@/components/DeletePositionPanel";
import { PositionHeader } from "@/components/PositionHeader";
import { UploadPanel } from "@/components/UploadPanel";
import { apiFetch } from "@/lib/api";
import { liveSession } from "@/lib/live-session";
import { getPosition } from "@/lib/positions";

export const metadata: Metadata = { title: "Position" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default function PositionPage({ params }: PageProps<"/positions/[id]">) {
  // The position is read at request time, so it sits behind a boundary.
  return (
    <Suspense fallback={<PageLoading />}>
      <PositionContent params={params} />
    </Suspense>
  );
}

async function PositionContent({
  params,
}: Pick<PageProps<"/positions/[id]">, "params">) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  const position = await getPosition(apiFetch, id);
  if (!position) notFound();
  // Deleting is for Managers. The API enforces it too; this only hides the button.
  const isManager = (await liveSession())?.roles.includes("Manager") ?? false;
  return (
    <main>
      <PositionHeader
        company={position.hiring_company}
        title={position.job_title}
        createdAt={position.created_at}
        actions={
          isManager && (
            <DeletePositionPanel
              positionId={position.id}
              jobTitle={position.job_title}
              candidateCount={position.candidates.length}
            />
          )
        }
      />
      <UploadPanel positionId={position.id} />
      <CandidateList
        positionId={position.id}
        candidates={position.candidates}
        canDelete={isManager}
      />
    </main>
  );
}
