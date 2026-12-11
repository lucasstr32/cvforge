import type { Metadata } from "next";
import { PageLoading } from "@/components/ui/PageLoading";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { TemplateReviewPanel } from "@/components/TemplateReviewPanel";
import { managerSession } from "@/lib/live-session";

export const metadata: Metadata = { title: "Template" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export default function TemplateReviewPage({
  params,
}: PageProps<"/templates/[id]">) {
  // The role check reads the session at request time, so it sits behind a boundary.
  return (
    <Suspense fallback={<PageLoading />}>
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
      <TemplateReviewPanel id={id} />
    </main>
  );
}
