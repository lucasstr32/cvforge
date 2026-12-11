import { Suspense } from "react";
import { AccountsPanel } from "@/components/AccountsPanel";
import { PageHeader } from "@/components/ui/PageHeader";
import { managerSession } from "@/lib/live-session";

export default function AccountsPage() {
  // The role check reads the session at request time, so it sits behind a boundary.
  return (
    <Suspense fallback={null}>
      <AccountsForManagers />
    </Suspense>
  );
}

async function AccountsForManagers() {
  // Managers only. The API enforces this too; this keeps a Consultant off an empty page.
  const user = await managerSession();
  return (
    <main>
      <PageHeader
        title="Accounts"
        description="Invite people, and block an account when someone leaves."
      />
      <AccountsPanel ownEmail={user.email} />
    </main>
  );
}
