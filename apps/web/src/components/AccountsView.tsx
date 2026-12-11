import type { FormEvent } from "react";
import { readableDay } from "../lib/dates";
import { accountMessage } from "../lib/account-client";
import type { Account } from "../lib/accounts-client";
import styles from "./AccountsView.module.css";
import buttons from "./buttons.module.css";
import { DialogButtons } from "./DialogButtons";
import { Modal } from "./Modal";
import { Spinner } from "./Spinner";
import { MessageLine } from "./ui/Field";
import { IconButton } from "./ui/IconAction";
import { Toast } from "./ui/Toast";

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
  onDismissNotice: () => void;
};

const STATUS = { invited: "Invited", active: "Active", blocked: "Blocked" };

const STATUS_BADGE = {
  invited: "badge badgeBrand",
  active: "badge badgeReady",
  blocked: "badge badgeFailed",
};

/** What the confirmation says for each action. */
const DIALOG: Record<
  AccountAction,
  {
    title: (email: string) => string;
    body: string;
    confirm: string;
    danger: boolean;
  }
> = {
  block: {
    title: (email) => `Block ${email}?`,
    body: "They are signed out at once and cannot sign in until you unblock them.",
    confirm: "Yes, block",
    danger: true,
  },
  unblock: {
    title: (email) => `Unblock ${email}?`,
    body: "They can sign in again with their password.",
    confirm: "Yes, unblock",
    danger: false,
  },
  promote: {
    title: (email) => `Make ${email} a Manager?`,
    body: "Managers can manage accounts and templates.",
    confirm: "Yes, change role",
    danger: false,
  },
  demote: {
    title: (email) => `Make ${email} a Consultant?`,
    body: "They lose their Manager rights at once.",
    confirm: "Yes, change role",
    danger: false,
  },
  delete: {
    title: (email) => `Delete ${email}?`,
    body: "Their positions will be reassigned to you. This cannot be undone.",
    confirm: "Yes, delete",
    danger: true,
  },
};

/** The actions in words. Delete comes after them, as an icon. */
const rowActions = (a: Account): [AccountAction, string, string][] => [
  a.status === "blocked"
    ? ["unblock", "Unblock", `Unblock ${a.email}`]
    : ["block", "Block", `Block ${a.email}`],
  a.role === "Manager"
    ? ["demote", "Make Consultant", `Make ${a.email} a Consultant`]
    : ["promote", "Make Manager", `Make ${a.email} a Manager`],
];

/** The invite form and the table of accounts. All state lives in AccountsPanel. */
export function AccountsView(props: AccountsViewProps) {
  const { accounts, problem, ownEmail, asking, busy, error, notice } = props;

  if (accounts === null) {
    return problem !== undefined ? (
      <MessageLine error={accountMessage(problem)} lines={2} />
    ) : (
      <p aria-live="polite" className={styles.loading}>
        <Spinner label="Loading the accounts…" />
      </p>
    );
  }
  const chosen = accounts.find((a) => a.id === asking?.id);

  const dialog = asking !== null ? DIALOG[asking.action] : undefined;

  return (
    <>
      <Toast message={notice} onDismiss={props.onDismissNotice} />
      <section aria-labelledby="invite-title" className="card">
        <h2 id="invite-title">Invite someone</h2>
        <form onSubmit={props.onInvite} className={styles.invite}>
          <label className={styles.control}>
            Email
            <input name="email" type="email" autoComplete="off" required />
          </label>
          <label className={styles.control}>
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
        {/* The room for a refusal is always there, so the table never moves. */}
        <MessageLine
          error={
            props.inviteError !== undefined
              ? accountMessage(props.inviteError)
              : undefined
          }
          lines={2}
        />
      </section>

      <section aria-labelledby="accounts-title" className={styles.accounts}>
        <h2 id="accounts-title">Accounts</h2>
        <div className={`tableCard ${styles.table}`}>
          <table aria-labelledby="accounts-title">
            <thead>
              <tr>
                <th scope="col">Email</th>
                <th scope="col" className={styles.colRole}>
                  Role
                </th>
                <th scope="col" className={styles.colStatus}>
                  Status
                </th>
                <th scope="col" className={styles.colCreated}>
                  Created
                </th>
                <th scope="col" className={styles.colActions}>
                  Actions
                </th>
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
                  <td>
                    <span className={STATUS_BADGE[a.status]}>
                      {STATUS[a.status]}
                    </span>
                  </td>
                  <td>{a.created_at ? readableDay(a.created_at) : "—"}</td>
                  <td>
                    {a.email.toLowerCase() !== ownEmail.toLowerCase() && (
                      <div className={buttons.row}>
                        {rowActions(a).map(([action, label, spoken]) => (
                          <button
                            key={action}
                            type="button"
                            aria-label={spoken}
                            onClick={() => props.onAsk({ id: a.id, action })}
                            disabled={busy}
                          >
                            {label}
                          </button>
                        ))}
                        <IconButton
                          icon="trash"
                          tip="Delete"
                          label={`Delete ${a.email}`}
                          danger
                          apart
                          disabled={busy}
                          onClick={() =>
                            props.onAsk({ id: a.id, action: "delete" })
                          }
                        />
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
          <MessageLine
            error={error !== undefined ? accountMessage(error) : undefined}
            lines={3}
          />
          <DialogButtons
            confirmLabel={dialog.confirm}
            busyLabel="Saving…"
            danger={dialog.danger}
            busy={busy}
            onConfirm={props.onConfirm}
            onCancel={() => props.onAsk(null)}
          />
        </Modal>
      )}
    </>
  );
}
