import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { TemplateReviewPanel } from "@/components/TemplateReviewPanel";
import { managerSession } from "@/lib/live-session";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default function TemplateReviewPage({
  params,
}: PageProps<"/templates/[id]">) {
  // The role check reads the session at request time, so it sits behind a boundary.
  return (
    <Suspense fallback={null}>
      <ReviewForManagers params={params} />
    </Suspense>
  );
}

async function ReviewForManagers({
  params,
}: Pick<PageProps<"/templates/[id]">, "params">) {
  // Managers only. The API enforces this too; this keeps a Consultant off the page.
  await managerSession();
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  return (
    <main>
      <p>
        <Link href="/templates" className="buttonLink">
          ← Templates
        </Link>
      </p>
      <h1>Review the new template</h1>
      <TemplateReviewPanel id={id} />
    </main>
  );
}
