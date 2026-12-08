"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  fetchAccounts,
  inviteAccount,
  setBlocked,
  type Account,
} from "../lib/accounts-client";
import { KNOWN_ROLES } from "../lib/auth-callbacks";
import { AccountsView } from "./AccountsView";

/** Holds the Accounts state: the list, the open confirmation and the invitation result. */
export function AccountsPanel({ ownEmail }: { ownEmail: string }) {
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [problem, setProblem] = useState<string>();
  const [asking, setAsking] = useState<{ id: string; blocked: boolean } | null>(
    null,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();
  const [inviteBusy, setInviteBusy] = useState(false);
  const [inviteError, setInviteError] = useState<string>();
  // Counts up to ask for the list again after a change.
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let stopped = false;
    void fetchAccounts().then((result) => {
      if (stopped) return;
      if (result.ok) setAccounts(result.accounts);
      else setProblem(result.code ?? "UNKNOWN");
    });
    return () => {
      stopped = true;
    };
  }, [reload]);

  async function invite(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const role = KNOWN_ROLES.find((known) => known === form.get("role"));
    if (!role) return;
    const email = String(form.get("email"));
    setInviteBusy(true);
    setInviteError(undefined);
    setNotice(undefined);
    const result = await inviteAccount(email, role);
    setInviteBusy(false);
    if (result.ok) {
      formElement.reset();
      setNotice(`Invitation sent to ${email.trim().toLowerCase()}.`);
      setReload((n) => n + 1);
    } else {
      setInviteError(result.code ?? "UNKNOWN");
    }
  }

  async function confirm() {
    if (asking === null) return;
    setBusy(true);
    setError(undefined);
    const result = await setBlocked(asking.id, asking.blocked);
    if (result.ok) {
      setAsking(null);
      setNotice(asking.blocked ? "Account blocked." : "Account unblocked.");
      setReload((n) => n + 1);
    } else {
      setError(result.code ?? "UNKNOWN");
    }
    setBusy(false);
  }

  return (
    <AccountsView
      accounts={accounts}
      problem={problem}
      ownEmail={ownEmail}
      asking={asking}
      busy={busy}
      error={error}
      notice={notice}
      inviteBusy={inviteBusy}
      inviteError={inviteError}
      onInvite={invite}
      onAsk={(next) => {
        setAsking(next);
        setError(undefined);
        setNotice(undefined);
      }}
      onConfirm={confirm}
    />
  );
}
