import {
  dayOf,
  isStoppedTemplate,
  minuteOf,
  personOf,
  stopTemplateMessage,
  templateMessage,
  templateRef,
  templateTitle,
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
import { Icon } from "./ui/Icon";
import { IconButton, IconLink } from "./ui/IconAction";
import { Toast } from "./ui/Toast";

/** The question in the open dialog: what to do, and with which version. */
export type Asking = { action: "activate" | "delete"; id: string };

/** A stop or a start again that was refused, shown in a toast because no dialog is open. */
export type Failure = { id: string; code: string | undefined; stop: boolean };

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
  failure: Failure | undefined;
  onAsk: (asking: Asking | null) => void;
  onConfirm: () => void;
  onStop: (id: string) => void;
  onStartAgain: (id: string) => void;
  onDismissDone: () => void;
  onDismissFailure: () => void;
};

/** The downloads of one version: small links, the same in the card and in the table. */
function Downloads({ version }: { version: TemplateVersion }) {
  return (
    <span className={styles.downloads}>
      <a href={`/api/templates/${version.id}/file`}>
        <Icon name="download" size={16} />
        Download template
      </a>
      <a href={`/api/templates/${version.id}/sample`}>
        <Icon name="download" size={16} />
        Download sample
      </a>
    </span>
  );
}

/** The name's description, if it has one. It wraps, so a long text never widens the page. */
const Description = ({ version }: { version: TemplateVersion }) =>
  version.description ? (
    <span className={`muted ${styles.description}`}>{version.description}</span>
  ) : null;

type ActionProps = Pick<TemplateVersionsViewProps, "busy" | "onAsk"> & {
  version: TemplateVersion;
};

const DeleteButton = ({ version, busy, onAsk }: ActionProps) => (
  <IconButton
    icon="trash"
    tip="Delete"
    label={`Delete ${templateRef(version)}`}
    danger
    disabled={busy}
    onClick={() => onAsk({ action: "delete", id: version.id })}
  />
);

const ViewLink = ({ version }: { version: TemplateVersion }) => (
  <IconLink
    icon="view"
    tip="View"
    label={`View ${templateRef(version)}`}
    href={`/templates/${version.id}`}
  />
);

/** A version that is not confirmed: its state in words. */
const UNFINISHED: Record<string, { badge: string; text: string }> = {
  analyzing: { badge: "", text: "Analysing…" },
  pending_review: { badge: "badgeReady", text: "Ready to review" },
  failed: { badge: "badgeFailed", text: "Couldn't be read" },
};

/** A stopped analysis is `failed`, but it is not a failure: a neutral badge. */
const STOPPED = { badge: "", text: "Stopped" };

/** The templates on their way, so one left during its analysis is found again. */
function Unfinished({
  versions,
  busy,
  onAsk,
  onStop,
  onStartAgain,
}: Pick<
  TemplateVersionsViewProps,
  "busy" | "onAsk" | "onStop" | "onStartAgain"
> & {
  versions: TemplateVersion[];
}) {
  return (
    <section aria-labelledby="unfinished-title" className={styles.section}>
      <h2 id="unfinished-title">Not in use yet</h2>
      <ul className={`card ${styles.unfinished}`} aria-live="polite">
        {versions.map((v) => {
          const state = isStoppedTemplate(v) ? STOPPED : UNFINISHED[v.status];
          if (state === undefined) return null;
          const uploaded = minuteOf(v.uploaded_at);
          const ref = templateRef(v);
          return (
            <li key={v.id}>
              <span className={styles.state}>
                {v.status === "analyzing" ? (
                  <Spinner label={state.text} />
                ) : (
                  <span className={`badge ${state.badge}`}>{state.text}</span>
                )}
              </span>
              <span className={styles.uploaded}>
                {v.name && <strong className={styles.name}>{v.name}</strong>}
                <Description version={v} />
                <span className="muted">
                  Uploaded {uploaded} by {personOf(v.uploaded_by)}
                </span>
              </span>
              <span className={buttons.row}>
                <ViewLink version={v} />
                {v.status === "analyzing" && (
                  <button
                    type="button"
                    aria-label={`Stop the analysis of ${ref}`}
                    onClick={() => onStop(v.id)}
                    disabled={busy}
                  >
                    Stop
                  </button>
                )}
                {v.status === "failed" && (
                  <button
                    type="button"
                    aria-label={`Start the analysis of ${ref} again`}
                    onClick={() => onStartAgain(v.id)}
                    disabled={busy}
                  >
                    Start again
                  </button>
                )}
                <DeleteButton version={v} busy={busy} onAsk={onAsk} />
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
  const { versions, problem, asking, busy, error, done, failure } = props;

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
      {/* One toast at a time, so two never sit on top of each other. */}
      {failure ? (
        <Toast
          tone="error"
          message={failureText(failure, versions)}
          onDismiss={props.onDismissFailure}
        />
      ) : (
        <Toast message={done} onDismiss={props.onDismissDone} />
      )}
      {unfinished.length > 0 && (
        <Unfinished
          versions={unfinished}
          busy={busy}
          onAsk={props.onAsk}
          onStop={props.onStop}
          onStartAgain={props.onStartAgain}
        />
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
                  <strong>{templateTitle(current)}</strong>
                  {current.name && (
                    <span className="muted">Version {current.number}</span>
                  )}
                  <Tooltip text="New reports are made with this template.">
                    <span className="badge badgeBrand">In use</span>
                  </Tooltip>
                </p>
                <Description version={current} />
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
                <Downloads version={current} />
                <ViewLink version={current} />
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
                      <th scope="col">Version</th>
                      <th scope="col" className={styles.colDay}>
                        Uploaded
                      </th>
                      <th scope="col" className={styles.colDay}>
                        Confirmed
                      </th>
                      <th scope="col" className={styles.colFiles}>
                        Files
                      </th>
                      <th scope="col" className={styles.colActions}>
                        Actions
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {earlier.map((v) => (
                      <tr key={v.id}>
                        <th scope="row">
                          {templateTitle(v)}
                          {v.name && (
                            <span className={`muted ${styles.by}`}>
                              Version {v.number}
                            </span>
                          )}
                          <Description version={v} />
                        </th>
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
                          <div className={buttons.row}>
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
                            <DeleteButton
                              version={v}
                              busy={busy}
                              onAsk={props.onAsk}
                            />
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
            chosen.number === null && !chosen.name
              ? "Delete this template?"
              : `Delete ${templateRef(chosen)}?`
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
          <h2 id="activate-title">Use {templateRef(chosen)}?</h2>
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

/** The words of a refused stop or start again, naming the template. */
function failureText(failure: Failure, versions: TemplateVersion[]): string {
  const version = versions.find((v) => v.id === failure.id);
  const words = failure.stop
    ? stopTemplateMessage(failure.code)
    : templateMessage(failure.code);
  const who = version ? templateRef(version) : "this template";
  return `${who[0].toUpperCase()}${who.slice(1)}: ${words}`;
}
