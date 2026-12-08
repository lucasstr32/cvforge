import {
  dayOf,
  shortId,
  templateMessage,
  type TemplateVersion,
} from "../lib/templates";
import styles from "./TemplateVersionsView.module.css";
import { Modal } from "./Modal";
import { Tooltip } from "./Tooltip";

type TemplateVersionsViewProps = {
  /** Null until the list has arrived. */
  versions: TemplateVersion[] | null;
  /** The code of a list that could not be loaded. */
  problem: string | undefined;
  /** The id of the version the dialog asks about, if it is open. */
  asking: string | null;
  busy: boolean;
  /** The code of a failed switch. */
  error: string | undefined;
  /** The number of the version that was just put back in use. */
  activated: number | null;
  onAsk: (id: string | null) => void;
  onActivate: () => void;
};

/** The table of confirmed versions. All state lives in TemplateVersionsPanel. */
export function TemplateVersionsView(props: TemplateVersionsViewProps) {
  const { versions, problem, asking, busy, error, activated } = props;

  if (versions === null) {
    return problem !== undefined ? (
      <p role="alert" className={styles.error}>
        {templateMessage(problem)}
      </p>
    ) : (
      <p aria-live="polite">Loading the versions…</p>
    );
  }
  if (versions.length === 0) {
    return <p>No template has been confirmed yet.</p>;
  }
  const chosen = versions.find((v) => v.id === asking);

  return (
    <section aria-labelledby="versions-title">
      <h2 id="versions-title">Versions</h2>
      {activated !== null && (
        <p role="status">Version {activated} is now in use.</p>
      )}
      <div className={styles.scroll}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">Version</th>
              <th scope="col">Uploaded</th>
              <th scope="col">Confirmed</th>
              <th scope="col">Files</th>
              <th scope="col">Action</th>
            </tr>
          </thead>
          <tbody>
            {versions.map((v) => (
              <tr key={v.id}>
                <th scope="row">Version {v.number}</th>
                <td>
                  {dayOf(v.uploaded_at)} by {shortId(v.uploaded_by)}
                </td>
                <td>
                  {dayOf(v.confirmed_at)} by {shortId(v.confirmed_by)}
                </td>
                <td className={styles.links}>
                  <a href={`/api/templates/${v.id}/file`}>Original template</a>
                  <a href={`/api/templates/${v.id}/sample`}>Sample report</a>
                </td>
                <td>
                  {v.in_use && (
                    <Tooltip text="New reports are made with this template.">
                      <span className={styles.badge}>In use</span>
                    </Tooltip>
                  )}
                  {!v.in_use && (
                    <button
                      type="button"
                      onClick={() => props.onAsk(v.id)}
                      disabled={busy}
                    >
                      Use this version
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {chosen !== undefined && (
        <Modal labelledBy="activate-title" onClose={() => props.onAsk(null)}>
          <h2 id="activate-title">Use version {chosen.number}?</h2>
          <p>
            New reports will use it from now on. Reports made with another
            version show as Outdated until you generate them again.
          </p>
          {error !== undefined && (
            <p role="alert" className={styles.error}>
              {templateMessage(error)}
            </p>
          )}
          <div className={styles.actions}>
            <button type="button" onClick={props.onActivate} disabled={busy}>
              Yes, use version {chosen.number}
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
    </section>
  );
}
