"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  fetchAccounts,
  inviteAccount,
  deleteAccount,
  setBlocked,
  setRole,
  type Account,
} from "../lib/accounts-client";
import { KNOWN_ROLES } from "../lib/auth-callbacks";
import { AccountsView, type Asking } from "./AccountsView";

/** Holds the Accounts state: the list, the open confirmation and the invitation result. */
export function AccountsPanel({ ownEmail }: { ownEmail: string }) {
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [problem, setProblem] = useState<string>();
  const [asking, setAsking] = useState<Asking | null>(null);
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

  async function run({ id, action }: Asking) {
    if (action === "delete") {
      const result = await deleteAccount(id);
      if (!result.ok) return result;
      const n = result.positionsReassigned;
      return {
        ok: true as const,
        notice:
          "Account deleted." +
          (n > 0
            ? ` ${n} ${n === 1 ? "position" : "positions"} reassigned to you.`
            : ""),
      };
    }
    if (action === "promote" || action === "demote") {
      const result = await setRole(
        id,
        action === "promote" ? "Manager" : "Consultant",
      );
      return result.ok
        ? { ok: true as const, notice: "Role changed." }
        : result;
    }
    const result = await setBlocked(id, action === "block");
    if (!result.ok) return result;
    return {
      ok: true as const,
      notice: action === "block" ? "Account blocked." : "Account unblocked.",
    };
  }

  async function confirm() {
    if (asking === null) return;
    setBusy(true);
    setError(undefined);
    const result = await run(asking);
    if (result.ok) {
      setAsking(null);
      setNotice(result.notice);
      setReload((n) => n + 1);
    } else {
      setError(result.code ?? "UNKNOWN");
    }
    setBusy(false);
  }

  const dismissNotice = useCallback(() => setNotice(undefined), []);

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
      onDismissNotice={dismissNotice}
    />
  );
}
