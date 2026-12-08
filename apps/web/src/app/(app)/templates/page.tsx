import { Suspense } from "react";
import { TemplateUploadPanel } from "@/components/TemplateUploadPanel";
import { TemplatesView } from "@/components/TemplatesView";
import { TemplateVersionsPanel } from "@/components/TemplateVersionsPanel";
import { managerSession } from "@/lib/live-session";

export default function TemplatesPage() {
  // The role check reads the session at request time, so it sits behind a boundary.
  return (
    <Suspense fallback={null}>
      <TemplatesForManagers />
    </Suspense>
  );
}

async function TemplatesForManagers() {
  // Managers only. The API enforces this too; this keeps a Consultant off an empty page.
  await managerSession();
  return (
    <TemplatesView
      upload={<TemplateUploadPanel />}
      versions={<TemplateVersionsPanel />}
    />
  );
}
