import {
  dayOf,
  isStoppedTemplate,
  orderVersions,
  splitVersions,
  personOf,
  stateOf,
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
import { IconButton } from "./ui/IconAction";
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
  /** Opens the page of one template. */
  onDetails: (id: string) => void;
  onConfirm: () => void;
  onStop: (id: string) => void;
  onStartAgain: (id: string) => void;
  onDismissDone: () => void;
  onDismissFailure: () => void;
};

/** The downloads of one version. A sample exists only once the template is confirmed. */
function Downloads({ version }: { version: TemplateVersion }) {
  return (
    <span className={styles.downloads}>
      <a href={`/api/templates/${version.id}/file`}>
        <Icon name="download" size={16} />
        Download template
      </a>
      {version.status === "confirmed" && (
        <a href={`/api/templates/${version.id}/sample`}>
          <Icon name="download" size={16} />
          Download sample
        </a>
      )}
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
    tip={
      version.in_use
        ? "To delete it, put another version in use first."
        : "Delete"
    }
    label={`Delete ${templateRef(version)}`}
    danger
    apart
    disabled={busy || version.in_use}
    onClick={() => onAsk({ action: "delete", id: version.id })}
  />
);

/** Opens the page of the template, where it is read, renamed and, if new, confirmed. */
const DetailsButton = ({
  version,
  onDetails,
}: {
  version: TemplateVersion;
  onDetails: (id: string) => void;
}) => (
  <button
    type="button"
    aria-label={`Details of ${templateRef(version)}`}
    onClick={() => onDetails(version.id)}
  >
    Details
  </button>
);

type RowProps = Pick<
  TemplateVersionsViewProps,
  "busy" | "onAsk" | "onDetails" | "onStop" | "onStartAgain"
> & { version: TemplateVersion };

/** The badge of a version. A tooltip says what it means, when there is more to say. */
function StateBadge({ version }: { version: TemplateVersion }) {
  const state = stateOf(version);
  if (state.kind === "analysing") return <Spinner label={state.text} />;
  const badge = <span className={`badge ${state.badge}`}>{state.text}</span>;
  if (version.status === "confirmed") {
    const confirmed = `Confirmed ${dayOf(version.confirmed_at)} by ${personOf(version.confirmed_by)}`;
    const text =
      state.kind === "in_use"
        ? `New reports are made with this template. ${confirmed}`
        : confirmed;
    return <Tooltip text={text}>{badge}</Tooltip>;
  }
  return badge;
}

/** The buttons of one row: what can be done depends on the state. */
function RowActions({
  version: v,
  busy,
  onAsk,
  onDetails,
  onStop,
  onStartAgain,
}: RowProps) {
  const { kind } = stateOf(v);
  const ref = templateRef(v);
  if (kind === "ready")
    return (
      <div className={buttons.row}>
        <button
          type="button"
          className={buttons.useAction}
          aria-label={`Review ${ref}`}
          onClick={() => onDetails(v.id)}
        >
          Review
        </button>
        <DeleteButton version={v} busy={busy} onAsk={onAsk} />
      </div>
    );
  return (
    <div className={buttons.row}>
      {kind !== "failed" && kind !== "stopped" && (
        <DetailsButton version={v} onDetails={onDetails} />
      )}
      {kind === "analysing" && (
        <button
          type="button"
          aria-label={`Stop the analysis of ${ref}`}
          onClick={() => onStop(v.id)}
          disabled={busy}
        >
          Stop
        </button>
      )}
      {(kind === "failed" || kind === "stopped") && (
        <button
          type="button"
          className={buttons.retryAction}
          aria-label={`Analyse ${ref} again`}
          onClick={() => onStartAgain(v.id)}
          disabled={busy}
        >
          <Icon name="retry" size={16} />
          Analyse again
        </button>
      )}
      {kind === "not_in_use" && (
        <button
          type="button"
          className={buttons.useAction}
          aria-label={`Use ${ref}`}
          onClick={() => onAsk({ action: "activate", id: v.id })}
          disabled={busy}
        >
          Use this version
        </button>
      )}
      <DeleteButton version={v} busy={busy} onAsk={onAsk} />
    </div>
  );
}

/** Why a template is not available, in plain words. */
const reasonOf = (v: TemplateVersion) =>
  isStoppedTemplate(v)
    ? "The analysis was stopped before it finished."
    : templateMessage(v.note);

function VersionRow(props: RowProps & { withFiles: boolean }) {
  const v = props.version;
  return (
    <tr data-template-id={v.id} className={v.in_use ? styles.inUse : undefined}>
      <th scope="row" className={styles.template}>
        <span className={styles.name}>{templateTitle(v)}</span>
        {v.name && v.number !== null && (
          <span className={`muted ${styles.by}`}>Version {v.number}</span>
        )}
        <Description version={v} />
      </th>
      <td>
        <StateBadge version={v} />
      </td>
      <td className={styles.colDay}>
        {dayOf(v.uploaded_at)}
        <span className={`muted ${styles.by}`}>
          by {personOf(v.uploaded_by)}
        </span>
      </td>
      {props.withFiles ? (
        <td className={styles.colFiles}>
          <Downloads version={v} />
        </td>
      ) : (
        <td className={styles.reason}>{reasonOf(v)}</td>
      )}
      <td>
        <RowActions {...props} />
      </td>
    </tr>
  );
}

/** One table of versions. The templates that could not be analysed show a reason instead of the files. */
function VersionsTable({
  id,
  title,
  versions,
  withFiles,
  help,
  props,
}: {
  id: string;
  title: string;
  /** One line under the heading, when the table needs explaining. */
  help?: string;
  versions: TemplateVersion[];
  withFiles: boolean;
  props: TemplateVersionsViewProps;
}) {
  return (
    <section aria-labelledby={id} className={styles.section}>
      <h2 id={id}>{title}</h2>
      {help && <p className="muted">{help}</p>}
      <div className={`tableCard ${styles.table}`} aria-live="polite">
        <table aria-labelledby={id}>
          <thead>
            <tr>
              <th scope="col">Template</th>
              <th scope="col" className={styles.colState}>
                State
              </th>
              <th scope="col" className={styles.colDay}>
                Uploaded
              </th>
              {withFiles ? (
                <th scope="col" className={styles.colFiles}>
                  Files
                </th>
              ) : (
                <th scope="col">Reason</th>
              )}
              <th scope="col" className={styles.colActions}>
                Actions
              </th>
            </tr>
          </thead>
          <tbody>
            {versions.map((v) => (
              <VersionRow
                key={v.id}
                version={v}
                withFiles={withFiles}
                busy={props.busy}
                onAsk={props.onAsk}
                onDetails={props.onDetails}
                onStop={props.onStop}
                onStartAgain={props.onStartAgain}
              />
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** The versions in two tables: the ones to review or use, and the ones that could not be analysed: the one in use, the ones on their way and the older ones. All state lives in TemplateVersionsPanel. */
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
  const { reviewable, unanalysed } = splitVersions(versions);
  const hasConfirmed = versions.some((v) => v.status === "confirmed");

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
      {!hasConfirmed && (
        <p className="card muted">
          No template has been confirmed yet. Upload a Word file above, check
          what we found, and confirm it.
        </p>
      )}
      {reviewable.length > 0 && (
        <VersionsTable
          id="versions-title"
          title="Templates"
          versions={orderVersions(reviewable)}
          withFiles
          props={props}
        />
      )}
      {unanalysed.length > 0 && (
        <VersionsTable
          id="unanalysed-title"
          title="Not available"
          help="These templates couldn't be analysed, so they can't be reviewed or used. Analyse one again, or delete it."
          versions={orderVersions(unanalysed)}
          withFiles={false}
          props={props}
        />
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
