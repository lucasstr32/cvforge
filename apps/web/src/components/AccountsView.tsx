import type { FormEvent } from "react";
import { accountMessage } from "../lib/account-client";
import type { Account } from "../lib/accounts-client";
import { Modal } from "./Modal";
import styles from "./AccountsView.module.css";

type AccountsViewProps = {
  /** Null until the list has arrived. */
  accounts: Account[] | null;
  /** The code of a list that could not be loaded. */
  problem: string | undefined;
  /** The signed-in Manager's email: that row has no Block button. */
  ownEmail: string;
  /** The account the confirmation asks about, and what it would do. */
  asking: { id: string; blocked: boolean } | null;
  busy: boolean;
  /** The code of a failed block or unblock. */
  error: string | undefined;
  /** A line about what just worked. */
  notice: string | undefined;
  inviteBusy: boolean;
  /** The code of a failed invitation. */
  inviteError: string | undefined;
  onInvite: (event: FormEvent<HTMLFormElement>) => void;
  onAsk: (asking: { id: string; blocked: boolean } | null) => void;
  onConfirm: () => void;
};

const STATUS = { invited: "Invited", active: "Active", blocked: "Blocked" };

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
                <th scope="col">Action</th>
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
                      <button
                        type="button"
                        onClick={() =>
                          props.onAsk({
                            id: a.id,
                            blocked: a.status !== "blocked",
                          })
                        }
                        disabled={busy}
                      >
                        {a.status === "blocked" ? "Unblock" : "Block"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {chosen !== undefined && asking !== null && (
        <Modal labelledBy="block-title" onClose={() => props.onAsk(null)}>
          <h2 id="block-title">
            {asking.blocked ? "Block" : "Unblock"} {chosen.email}?
          </h2>
          <p>
            {asking.blocked
              ? "They are signed out at once and cannot sign in until you unblock them."
              : "They can sign in again with their password."}
          </p>
          {error !== undefined && (
            <p role="alert" className={styles.error}>
              {accountMessage(error)}
            </p>
          )}
          <div className={styles.actions}>
            <button type="button" onClick={props.onConfirm} disabled={busy}>
              Yes, {asking.blocked ? "block" : "unblock"}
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
