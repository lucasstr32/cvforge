import Link from "next/link";
import {
  elementOf,
  templateMessage,
  treeSummary,
  type Choices,
  type Selected,
  type TemplateReview,
} from "../lib/templates";
import { AnalysingNotice } from "./AnalysingNotice";
import { DialogButtons } from "./DialogButtons";
import { DocumentViewer } from "./DocumentViewer";
import { Modal } from "./Modal";
import { ReviewList, type ReviewListProps } from "./ReviewList";
import { Spinner } from "./Spinner";
import styles from "./TemplateReviewView.module.css";
import { MessageLine } from "./ui/Field";
import { Icon } from "./ui/Icon";
import { PageHeader } from "./ui/PageHeader";

export type Finished =
  { kind: "confirmed"; number: number | null } | { kind: "cancelled" };

/** The sample report, with a value for everything or without one for the selected element. */
export type Preview = "with" | "without";

type TemplateReviewViewProps = Pick<
  ReviewListProps,
  | "selected"
  | "busy"
  | "onSelect"
  | "onChooseField"
  | "onChooseSection"
  | "onReset"
> & {
  id: string;
  /** Null until the first answer arrives. */
  review: TemplateReview | null;
  /** The code of a failed load, if any. It is turned into a message here. */
  problem: string | undefined;
  choices: Choices;
  preview: Preview;
  /** The choices to draw the sample with, as the preview route takes them. */
  previewBody: string;
  dialog: "confirm" | "cancel" | null;
  /** The code of a failed confirm, cancel or retry, if any. */
  error: string | undefined;
  finished: Finished | undefined;
  onPreview: (preview: Preview) => void;
  onDialog: (dialog: "confirm" | "cancel" | null) => void;
  onConfirm: () => void;
  onCancel: () => void;
  onRetry: () => void;
};

const BACK = { href: "/templates", label: "Templates" };

/**
 * The page of one template, in plain words for a Manager: the document on one side, what to do
 * on the other. All state lives in TemplateReviewPanel.
 */
export function TemplateReviewView(props: TemplateReviewViewProps) {
  const { id, review, problem, finished } = props;
  if (finished?.kind === "confirmed") {
    return (
      <Notice
        title={
          finished.number === null
            ? "This template is now in use."
            : `Template version ${finished.number} is now in use.`
        }
        text="New reports will use it."
      >
        <Link href="/templates" className="buttonLink">
          See all templates
        </Link>
        <Link href="/positions" className="buttonLink buttonLinkPrimary">
          Go to positions
        </Link>
      </Notice>
    );
  }
  if (finished?.kind === "cancelled" || review?.status === "cancelled") {
    return (
      <Notice title="This template was discarded." text="Its file was deleted.">
        <Link href="/templates" className="buttonLink">
          Back to templates
        </Link>
      </Notice>
    );
  }
  if (problem !== undefined) {
    return (
      <Notice title="Template" alert={templateMessage(problem)}>
        <Link href="/templates" className="buttonLink">
          Back to templates
        </Link>
      </Notice>
    );
  }
  if (review === null) {
    return (
      <p aria-live="polite">
        <Spinner label="Loading…" />
      </p>
    );
  }
  if (review.status === "failed") {
    return (
      <Notice
        title="We could not read this template"
        alert={templateMessage(review.note)}
      >
        <Link href="/templates" className="buttonLink">
          Upload another template
        </Link>
        <button
          type="button"
          className={styles.primary}
          onClick={props.onRetry}
          disabled={props.busy}
        >
          {props.busy ? "Retrying…" : "Retry analysis"}
        </button>
        <div className={styles.full}>
          <MessageLine
            error={
              props.error === undefined
                ? undefined
                : templateMessage(props.error)
            }
          />
        </div>
      </Notice>
    );
  }
  if (review.status === "analyzing" || review.tree === null) {
    return (
      <>
        <PageHeader
          back={BACK}
          title="Review the new template"
          description="This is the file you uploaded. Nothing changes until you confirm."
        />
        <div className={styles.columns}>
          <div className={styles.document}>
            <DocumentViewer
              url={`/api/templates/${id}/file`}
              label="The uploaded template"
            />
          </div>
          <AnalysingNotice />
        </div>
      </>
    );
  }
  return <Review {...props} tree={review.tree} status={review.status} />;
}

/** A short message in the place of the review, with what to do next. */
function Notice({
  title,
  text,
  alert,
  children,
}: {
  title: string;
  text?: string;
  alert?: string;
  children: React.ReactNode;
}) {
  return (
    <>
      <PageHeader back={BACK} title={title} />
      <div className={`card ${styles.notice}`}>
        {text !== undefined && <p role="status">{text}</p>}
        {alert !== undefined && (
          <p role="alert" className={styles.error}>
            {alert}
          </p>
        )}
        <div className={styles.actions}>{children}</div>
      </div>
    </>
  );
}

function Review(
  props: TemplateReviewViewProps & {
    tree: NonNullable<TemplateReview["tree"]>;
    status: string;
  },
) {
  const { id, tree, status, choices, dialog, busy, preview } = props;
  const readOnly = status !== "pending_review";
  const element = elementOf(tree, choices, props.selected);
  const error =
    props.error === undefined ? undefined : templateMessage(props.error);
  return (
    <>
      <PageHeader
        back={BACK}
        title={readOnly ? "Confirmed template" : "Review the new template"}
        description={
          readOnly
            ? "A sample report, and what happens when a CV has no value."
            : `${treeSummary(tree)} Check the sample report, then use the template.`
        }
        actions={
          !readOnly && (
            <>
              <button
                type="button"
                onClick={() => props.onDialog("cancel")}
                disabled={busy}
              >
                Discard
              </button>
              <button
                type="button"
                className={styles.primary}
                onClick={() => props.onDialog("confirm")}
                disabled={busy}
              >
                Use this template
              </button>
            </>
          )
        }
      />

      <div className={styles.columns}>
        <section className={styles.document} aria-label="Sample report">
          <div className={styles.toolbar}>
            <div className={styles.switch} role="group" aria-label="Preview">
              <button
                type="button"
                aria-pressed={preview === "with"}
                onClick={() => props.onPreview("with")}
              >
                With value
              </button>
              <button
                type="button"
                aria-pressed={preview === "without"}
                disabled={!element?.outcome}
                onClick={() => props.onPreview("without")}
              >
                Without value
              </button>
            </div>
            <a
              href={`/api/templates/${id}/sample`}
              className={`buttonLink ${styles.download}`}
            >
              <Icon name="download" size={16} />
              Download sample
            </a>
          </div>
          <p className={styles.caption} aria-live="polite">
            {captionFor(element, preview)}
          </p>
          <DocumentViewer
            url={`/api/templates/${id}/preview`}
            body={props.previewBody}
            label="Sample report preview"
            selected={props.selected}
            onSelect={props.onSelect}
          />
        </section>
        <ReviewList {...props} readOnly={readOnly} />
      </div>

      {dialog === "confirm" && (
        <Modal labelledBy="dialog-title" onClose={() => props.onDialog(null)}>
          <h2 id="dialog-title">Use this template?</h2>
          <p>
            New reports will use it from now on. Positions that already have
            reports keep the template they started with until you update them.
          </p>
          <MessageLine error={error} />
          <DialogButtons
            confirmLabel="Yes, use this template"
            busyLabel="Confirming…"
            busy={busy}
            onConfirm={props.onConfirm}
            onCancel={() => props.onDialog(null)}
          />
        </Modal>
      )}
      {dialog === "cancel" && (
        <Modal labelledBy="dialog-title" onClose={() => props.onDialog(null)}>
          <h2 id="dialog-title">Discard this template?</h2>
          <p>The uploaded file will be deleted. This cannot be undone.</p>
          <MessageLine error={error} />
          <DialogButtons
            confirmLabel="Yes, discard it"
            busyLabel="Discarding…"
            danger
            busy={busy}
            onConfirm={props.onCancel}
            onCancel={() => props.onDialog(null)}
          />
        </Modal>
      )}
    </>
  );
}

/** One line over the document that says what it is showing. */
function captionFor(element: Selected | null, preview: Preview): string {
  if (element === null)
    return "A sample with made-up values. Select an element to find it here.";
  const { label, outcome, kind } = element;
  if (outcome === null) return `${label} is filled in on every report.`;
  if (preview === "with") return `${label}, when the CV has it.`;
  if (outcome === "blank") return `${label} stays, with an empty space.`;
  return kind === "section"
    ? `The whole ${label} section is left out.`
    : `${label} is left out.`;
}
