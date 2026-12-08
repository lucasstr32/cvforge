import type { FormEvent } from "react";
import { accountMessage } from "../lib/account-client";
import type { Account } from "../lib/accounts-client";
import { Modal } from "./Modal";
import styles from "./AccountsView.module.css";

export type AccountAction =
  "block" | "unblock" | "promote" | "demote" | "delete";

export type Asking = { id: string; action: AccountAction };

type AccountsViewProps = {
  /** Null until the list has arrived. */
  accounts: Account[] | null;
  /** The code of a list that could not be loaded. */
  problem: string | undefined;
  /** The signed-in Manager's email: that row has no action buttons. */
  ownEmail: string;
  /** The account the confirmation asks about, and what it would do. */
  asking: Asking | null;
  busy: boolean;
  /** The code of a failed action. */
  error: string | undefined;
  /** A line about what just worked. */
  notice: string | undefined;
  inviteBusy: boolean;
  /** The code of a failed invitation. */
  inviteError: string | undefined;
  onInvite: (event: FormEvent<HTMLFormElement>) => void;
  onAsk: (asking: Asking | null) => void;
  onConfirm: () => void;
};

const STATUS = { invited: "Invited", active: "Active", blocked: "Blocked" };

/** What the confirmation says for each action. */
const DIALOG: Record<
  AccountAction,
  { title: (email: string) => string; body: string; confirm: string }
> = {
  block: {
    title: (email) => `Block ${email}?`,
    body: "They are signed out at once and cannot sign in until you unblock them.",
    confirm: "Yes, block",
  },
  unblock: {
    title: (email) => `Unblock ${email}?`,
    body: "They can sign in again with their password.",
    confirm: "Yes, unblock",
  },
  promote: {
    title: (email) => `Make ${email} a Manager?`,
    body: "Managers can manage accounts and templates.",
    confirm: "Yes, change role",
  },
  demote: {
    title: (email) => `Make ${email} a Consultant?`,
    body: "They lose their Manager rights at once.",
    confirm: "Yes, change role",
  },
  delete: {
    title: (email) => `Delete ${email}?`,
    body: "Their positions will be reassigned to you. This cannot be undone.",
    confirm: "Yes, delete",
  },
};

const rowActions = (a: Account): [AccountAction, string][] => [
  a.status === "blocked" ? ["unblock", "Unblock"] : ["block", "Block"],
  a.role === "Manager"
    ? ["demote", "Make Consultant"]
    : ["promote", "Make Manager"],
  ["delete", "Delete"],
];

/** The invite form and the table of accounts. All state lives in AccountsPanel. */
export function AccountsView(props: AccountsViewProps) {
  const { accounts, problem, ownEmail, asking, busy, error, notice } = props;

  if (accounts === null) {
    return problem !== undefined ? (
      <p role="alert" className={styles.error}>
        {accountMessage(problem)}
      </p>
    ) : (
      <p aria-live="polite">Loading the accounts…</p>
    );
  }
  const chosen = accounts.find((a) => a.id === asking?.id);

  const dialog = asking !== null ? DIALOG[asking.action] : undefined;

  return (
    <>
      <section aria-labelledby="invite-title">
        <h2 id="invite-title">Invite someone</h2>
        <form onSubmit={props.onInvite} className={styles.invite}>
          <label>
            Email
            <input name="email" type="email" autoComplete="off" required />
          </label>
          <label>
            Role
            <select name="role" defaultValue="Consultant">
              <option value="Consultant">Consultant</option>
              <option value="Manager">Manager</option>
            </select>
          </label>
          <button type="submit" disabled={props.inviteBusy}>
            Send invitation
          </button>
        </form>
        {props.inviteError !== undefined && (
          <p role="alert" className={styles.error}>
            {accountMessage(props.inviteError)}
          </p>
        )}
      </section>

      {notice !== undefined && <p role="status">{notice}</p>}

      <section aria-labelledby="accounts-title">
        <h2 id="accounts-title">Accounts</h2>
        <div className={styles.scroll}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Email</th>
                <th scope="col">Role</th>
                <th scope="col">Status</th>
                <th scope="col">Created</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {accounts.map((a) => (
                <tr key={a.id}>
                  <th scope="row">
                    <span className="truncate" title={a.email}>
                      {a.email}
                    </span>
                  </th>
                  <td>{a.role}</td>
                  <td>{STATUS[a.status]}</td>
                  <td>{a.created_at?.slice(0, 10) ?? "—"}</td>
                  <td>
                    {a.email.toLowerCase() !== ownEmail.toLowerCase() && (
                      <div className={styles.rowActions}>
                        {rowActions(a).map(([action, label]) => (
                          <button
                            key={action}
                            type="button"
                            onClick={() => props.onAsk({ id: a.id, action })}
                            disabled={busy}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {chosen !== undefined && dialog !== undefined && (
        <Modal labelledBy="block-title" onClose={() => props.onAsk(null)}>
          <h2 id="block-title">{dialog.title(chosen.email)}</h2>
          <p>{dialog.body}</p>
          {error !== undefined && (
            <p role="alert" className={styles.error}>
              {accountMessage(error)}
            </p>
          )}
          <div className={styles.actions}>
            <button type="button" onClick={props.onConfirm} disabled={busy}>
              {dialog.confirm}
            </button>
            <button
              type="button"
              onClick={() => props.onAsk(null)}
              disabled={busy}
            >
              Go back
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}
