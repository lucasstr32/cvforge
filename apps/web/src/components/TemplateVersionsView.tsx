import Link from "next/link";
import {
  dayOf,
  minuteOf,
  personOf,
  templateMessage,
  type TemplateVersion,
} from "../lib/templates";
import buttons from "./buttons.module.css";
import { DeleteDialog } from "./DeleteDialog";
import { DialogButtons } from "./DialogButtons";
import { Modal } from "./Modal";
import { Spinner } from "./Spinner";
import styles from "./TemplateVersionsView.module.css";
import { Tooltip } from "./Tooltip";
import { MessageLine } from "./ui/Field";
import { Toast } from "./ui/Toast";

/** The question in the open dialog: what to do, and with which version. */
export type Asking = { action: "activate" | "delete"; id: string };

type TemplateVersionsViewProps = {
  /** Null until the list has arrived. */
  versions: TemplateVersion[] | null;
  /** The code of a list that could not be loaded. */
  problem: string | undefined;
  asking: Asking | null;
  busy: boolean;
  /** The code of a failed switch or deletion. */
  error: string | undefined;
  /** What was just done, in words. */
  done: string | undefined;
  onAsk: (asking: Asking | null) => void;
  onConfirm: () => void;
  onDismissDone: () => void;
};

/** The downloads of one version: small links, the same in the card and in the table. */
function Downloads({ version }: { version: TemplateVersion }) {
  return (
    <span className={styles.downloads}>
      <a href={`/api/templates/${version.id}/file`}>Download template</a>
      <a href={`/api/templates/${version.id}/sample`}>Download sample</a>
    </span>
  );
}

const ViewLink = ({ version }: { version: TemplateVersion }) => (
  <Link href={`/templates/${version.id}`} className="buttonLink">
    View
  </Link>
);

/** A version that is not confirmed: its state in words, and what its link is for. */
const UNFINISHED: Record<
  string,
  { badge: string; text: string; link: string }
> = {
  analyzing: { badge: "", text: "Analysing…", link: "Open" },
  pending_review: {
    badge: "badgeReady",
    text: "Ready to review",
    link: "Review",
  },
  failed: { badge: "badgeFailed", text: "Couldn't be read", link: "Open" },
};

/** The templates on their way, so one left during its analysis is found again. */
function Unfinished({
  versions,
  busy,
  onAsk,
}: Pick<TemplateVersionsViewProps, "busy" | "onAsk"> & {
  versions: TemplateVersion[];
}) {
  return (
    <section aria-labelledby="unfinished-title" className={styles.section}>
      <h2 id="unfinished-title">Not in use yet</h2>
      <ul className={`card ${styles.unfinished}`} aria-live="polite">
        {versions.map((v) => {
          const state = UNFINISHED[v.status];
          if (state === undefined) return null;
          const uploaded = minuteOf(v.uploaded_at);
          return (
            <li key={v.id}>
              <span className={styles.state}>
                {v.status === "analyzing" ? (
                  <Spinner label={state.text} />
                ) : (
                  <span className={`badge ${state.badge}`}>{state.text}</span>
                )}
              </span>
              <span className={`muted ${styles.uploaded}`}>
                Uploaded {uploaded} by {personOf(v.uploaded_by)}
              </span>
              <span className={styles.actions}>
                <Link
                  href={`/templates/${v.id}`}
                  className="buttonLink"
                  aria-label={`${state.link} the template uploaded ${uploaded}`}
                >
                  {state.link}
                </Link>
                <button
                  type="button"
                  className={buttons.quietDanger}
                  aria-label={`Delete the template uploaded ${uploaded}`}
                  onClick={() => onAsk({ action: "delete", id: v.id })}
                  disabled={busy}
                >
                  Delete
                </button>
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** The unfinished ones, the version in use, then a table of the earlier ones. All state lives in TemplateVersionsPanel. */
export function TemplateVersionsView(props: TemplateVersionsViewProps) {
  const { versions, problem, asking, busy, error, done } = props;

  if (versions === null) {
    return problem !== undefined ? (
      <MessageLine error={templateMessage(problem)} lines={2} />
    ) : (
      <p aria-live="polite" className={styles.loading}>
        <Spinner label="Loading the versions…" />
      </p>
    );
  }
  const chosen = versions.find((v) => v.id === asking?.id);
  const unfinished = versions.filter((v) => v.status !== "confirmed");
  const confirmed = versions.filter((v) => v.status === "confirmed");
  const current = confirmed.find((v) => v.in_use);
  const earlier = confirmed.filter((v) => !v.in_use);

  return (
    <>
      <Toast message={done} onDismiss={props.onDismissDone} />
      {unfinished.length > 0 && (
        <Unfinished versions={unfinished} busy={busy} onAsk={props.onAsk} />
      )}
      {confirmed.length === 0 ? (
        <p className="card muted">
          No template has been confirmed yet. Upload a Word file above, check
          what we found, and confirm it.
        </p>
      ) : (
        <section aria-labelledby="versions-title" className={styles.section}>
          <h2 id="versions-title">Versions</h2>
          {current && (
            <article
              className={`card ${styles.current}`}
              aria-label="The version in use"
            >
              <div className={styles.currentText}>
                <p className={styles.currentTitle}>
                  <strong>Version {current.number}</strong>
                  <Tooltip text="New reports are made with this template.">
                    <span className="badge badgeBrand">In use</span>
                  </Tooltip>
                </p>
                <p className="muted">
                  Uploaded {dayOf(current.uploaded_at)} by{" "}
                  {personOf(current.uploaded_by)}. Confirmed{" "}
                  {dayOf(current.confirmed_at)} by{" "}
                  {personOf(current.confirmed_by)}.
                </p>
                {earlier.length > 0 && (
                  <p className="muted">
                    To delete it, put another version in use first.
                  </p>
                )}
              </div>
              <div className={styles.currentLinks}>
                <ViewLink version={current} />
                <Downloads version={current} />
              </div>
            </article>
          )}
          {earlier.length > 0 && (
            <>
              <h3 id="earlier-title">Earlier versions</h3>
              <div className={`tableCard ${styles.table}`}>
                <table aria-labelledby="earlier-title">
                  <thead>
                    <tr>
                      <th scope="col" className={styles.colVersion}>
                        Version
                      </th>
                      <th scope="col" className={styles.colDay}>
                        Uploaded
                      </th>
                      <th scope="col" className={styles.colDay}>
                        Confirmed
                      </th>
                      <th scope="col" className={styles.colFiles}>
                        Files
                      </th>
                      <th scope="col">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {earlier.map((v) => (
                      <tr key={v.id}>
                        <th scope="row">Version {v.number}</th>
                        <td>
                          {dayOf(v.uploaded_at)}
                          <span className={`muted ${styles.by}`}>
                            by {personOf(v.uploaded_by)}
                          </span>
                        </td>
                        <td>
                          {dayOf(v.confirmed_at)}
                          <span className={`muted ${styles.by}`}>
                            by {personOf(v.confirmed_by)}
                          </span>
                        </td>
                        <td>
                          <Downloads version={v} />
                        </td>
                        <td>
                          <div className={styles.actions}>
                            <ViewLink version={v} />
                            <button
                              type="button"
                              onClick={() =>
                                props.onAsk({ action: "activate", id: v.id })
                              }
                              disabled={busy}
                            >
                              Use this version
                            </button>
                            <button
                              type="button"
                              className={buttons.quietDanger}
                              aria-label={`Delete version ${v.number}`}
                              onClick={() =>
                                props.onAsk({ action: "delete", id: v.id })
                              }
                              disabled={busy}
                            >
                              Delete
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>
      )}

      {chosen !== undefined && asking?.action === "delete" && (
        <DeleteDialog
          title={
            chosen.number === null
              ? "Delete this template?"
              : `Delete version ${chosen.number}?`
          }
          details={
            chosen.number === null
              ? "The uploaded file will be permanently deleted."
              : "Its file will be permanently deleted. Reports made with it stay, and can still be downloaded."
          }
          busy={busy}
          error={error}
          onConfirm={props.onConfirm}
          onCancel={() => props.onAsk(null)}
        />
      )}
      {chosen !== undefined && asking?.action === "activate" && (
        <Modal labelledBy="activate-title" onClose={() => props.onAsk(null)}>
          <h2 id="activate-title">Use version {chosen.number}?</h2>
          <p>
            New reports will use it from now on. Reports made with another
            version show as Outdated until you generate them again.
          </p>
          <MessageLine
            error={error !== undefined ? templateMessage(error) : undefined}
            lines={2}
          />
          <DialogButtons
            confirmLabel={`Yes, use version ${chosen.number}`}
            busyLabel="Switching…"
            busy={busy}
            onConfirm={props.onConfirm}
            onCancel={() => props.onAsk(null)}
          />
        </Modal>
      )}
    </>
  );
}
