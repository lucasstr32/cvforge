import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { CandidateList } from "@/components/CandidateList";
import { DeletePositionPanel } from "@/components/DeletePositionPanel";
import { PositionHeading } from "@/components/PositionHeading";
import { UploadPanel } from "@/components/UploadPanel";
import { apiFetch } from "@/lib/api";
import { liveSession } from "@/lib/live-session";
import { getPosition } from "@/lib/positions";
import styles from "./page.module.css";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default function PositionPage({ params }: PageProps<"/positions/[id]">) {
  // The position is read at request time, so it sits behind a boundary.
  return (
    <Suspense fallback={null}>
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
  // Deleting is for Managers. The API enforces it too; this only hides the buttons.
  const isManager = (await liveSession())?.roles.includes("Manager") ?? false;
  return (
    <main className={styles.page}>
      <Link href="/positions" className={`buttonLink ${styles.back}`}>
        ← Positions
      </Link>
      {/* The panel renders its button and, when asked, its dialog straight into this row. The
          dialog is full width, so it wraps onto its own line under the title. */}
      <div className={styles.header}>
        <div className={styles.title}>
          <PositionHeading
            company={position.hiring_company}
            title={position.job_title}
            createdAt={position.created_at}
          />
        </div>
        {isManager && (
          <DeletePositionPanel
            positionId={position.id}
            jobTitle={position.job_title}
            candidateCount={position.candidates.length}
          />
        )}
      </div>
      <UploadPanel positionId={position.id} />
      <CandidateList
        positionId={position.id}
        candidates={position.candidates}
        canDelete={isManager}
      />
    </main>
  );
}
