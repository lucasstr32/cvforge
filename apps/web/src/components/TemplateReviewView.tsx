import Link from "next/link";
import {
  sourceText,
  templateMessage,
  treeSummary,
  whatWillBeRemoved,
  type Choices,
  type ReviewField,
  type ReviewSection,
  type TemplateReview,
  type WhenEmpty,
  type WhenMissing,
} from "../lib/templates";
import styles from "./TemplateReviewView.module.css";
import { AnalysingNotice } from "./AnalysingNotice";
import { Modal } from "./Modal";
import { Spinner } from "./Spinner";
import { Tooltip } from "./Tooltip";

export type Finished =
  { kind: "confirmed"; number: number | null } | { kind: "cancelled" };

type TemplateReviewViewProps = {
  id: string;
  /** Null until the first answer arrives. */
  review: TemplateReview | null;
  /** The code of a failed load, if any. It is turned into a message here. */
  problem: string | undefined;
  choices: Choices;
  dialog: "confirm" | "cancel" | null;
  busy: boolean;
  /** The code of a failed confirm, cancel or retry, if any. */
  error: string | undefined;
  finished: Finished | undefined;
  onChooseField: (key: string, value: WhenMissing) => void;
  onChooseSection: (key: string, value: WhenEmpty) => void;
  onDialog: (dialog: "confirm" | "cancel" | null) => void;
  onConfirm: () => void;
  onCancel: () => void;
  onRetry: () => void;
};

/**
 * The review page, in plain words for a Manager. All state lives in TemplateReviewPanel. The
 * analyzer's suggestion is marked on every choice, and what the choices mean for a report is
 * summed up before the buttons, so confirming without reading still shows the effect.
 */
export function TemplateReviewView(props: TemplateReviewViewProps) {
  const { review, problem, finished } = props;
  if (finished?.kind === "confirmed") {
    return (
      <div className={styles.page}>
        <p role="status">
          {finished.number === null
            ? "This template is now in use."
            : `Template version ${finished.number} is now in use.`}
        </p>
        <p>
          New reports will use it.{" "}
          <Link href="/positions">Go to positions</Link>
        </p>
      </div>
    );
  }
  if (finished?.kind === "cancelled") return <Discarded />;
  if (problem !== undefined) {
    return (
      <p role="alert" className={styles.error}>
        {templateMessage(problem)}
      </p>
    );
  }
  if (review === null) {
    return (
      <p aria-live="polite">
        <Spinner label="Loading…" />
      </p>
    );
  }
  if (review.status === "analyzing") {
    return <AnalysingNotice />;
  }
  if (review.status === "failed") {
    return (
      <div className={styles.page}>
        <p role="alert" className={styles.error}>
          {templateMessage(review.note)}
        </p>
        {props.error !== undefined && (
          <p role="alert" className={styles.error}>
            {templateMessage(props.error)}
          </p>
        )}
        <div className={styles.actions}>
          <button type="button" onClick={props.onRetry} disabled={props.busy}>
            {props.busy ? "Retrying…" : "Retry analysis"}
          </button>
          <Link href="/templates" className="buttonLink">
            Upload another template
          </Link>
        </div>
      </div>
    );
  }
  if (review.status === "cancelled") return <Discarded />;
  if (review.status !== "pending_review" || review.tree === null) {
    return <p>This template was already confirmed.</p>;
  }
  return <Review {...props} tree={review.tree} />;
}

function Discarded() {
  return (
    <div className={styles.page}>
      <p role="status">This template was discarded.</p>
      <p>
        <Link href="/templates" className="buttonLink">
          Back to templates
        </Link>
      </p>
    </div>
  );
}

function Review(
  props: TemplateReviewViewProps & {
    tree: NonNullable<TemplateReview["tree"]>;
  },
) {
  const { id, tree, choices, dialog, busy, error } = props;
  const removed = whatWillBeRemoved(tree, choices);
  return (
    <div className={styles.page}>
      <section>
        <h2>{treeSummary(tree)}</h2>
        <p>
          A field is one piece of information, such as a name or a date. A
          section is a group of lines under a heading, such as Education. For
          each one, choose what happens when a CV has nothing to put there. Each
          choice starts at what we suggest.
        </p>
      </section>

      {tree.warnings.length > 0 && (
        <section>
          <h2>Things to check</h2>
          <ul>
            {tree.warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        </section>
      )}

      <p className={styles.sample}>
        <a href={`/api/templates/${id}/sample`} className="buttonLink">
          Download a sample report
        </a>
        <br />
        Filled with made-up values marked SAMPLE, so you can see how the
        template looks.
      </p>

      {tree.fields.length > 0 && (
        <section className={styles.section}>
          <h3>Cover and header</h3>
          {tree.fields.map((field) => (
            <FieldChoice key={field.key} field={field} {...props} />
          ))}
        </section>
      )}
      {tree.sections.map((section) => (
        <SectionChoice key={section.key} section={section} {...props} />
      ))}

      <section className={styles.effect}>
        <h2>What will be left out</h2>
        {removed.fields.length === 0 && removed.sections.length === 0 ? (
          <p>
            Nothing will be left out: a field with no value keeps its label and
            stays blank.
          </p>
        ) : (
          <>
            <p>
              When a CV has nothing for these, they are removed from the report:
            </p>
            {removed.fields.length > 0 && (
              <p>Fields: {removed.fields.join(", ")}</p>
            )}
            {removed.sections.length > 0 && (
              <p>Sections: {removed.sections.join(", ")}</p>
            )}
          </>
        )}
      </section>

      {error !== undefined && (
        <p role="alert" className={styles.error}>
          {templateMessage(error)}
        </p>
      )}

      <div className={styles.actions}>
        <button
          type="button"
          onClick={() => props.onDialog("confirm")}
          disabled={busy}
        >
          Use this template
        </button>
        <button
          type="button"
          onClick={() => props.onDialog("cancel")}
          disabled={busy}
        >
          Discard this template
        </button>
      </div>

      {dialog === "confirm" && (
        <Modal labelledBy="dialog-title" onClose={() => props.onDialog(null)}>
          <h2 id="dialog-title">Use this template?</h2>
          <p>
            New reports will use it from now on. Positions that already have
            reports keep the template they started with until you update them.
          </p>
          <div className={styles.actions}>
            <button type="button" onClick={props.onConfirm} disabled={busy}>
              {busy ? "Confirming…" : "Yes, use this template"}
            </button>
            <button
              type="button"
              onClick={() => props.onDialog(null)}
              disabled={busy}
            >
              Go back
            </button>
          </div>
        </Modal>
      )}
      {dialog === "cancel" && (
        <Modal labelledBy="dialog-title" onClose={() => props.onDialog(null)}>
          <h2 id="dialog-title">Discard this template?</h2>
          <p>The uploaded file will be deleted. This cannot be undone.</p>
          <div className={styles.actions}>
            <button type="button" onClick={props.onCancel} disabled={busy}>
              {busy ? "Discarding…" : "Yes, discard it"}
            </button>
            <button
              type="button"
              onClick={() => props.onDialog(null)}
              disabled={busy}
            >
              Keep reviewing
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}

type Choice<V extends string> = { value: V; text: string };

const FIELD_CHOICES: Choice<WhenMissing>[] = [
  { value: "remove_line", text: "Remove the line" },
  { value: "keep_label_blank", text: "Keep the label and leave it blank" },
];

const SECTION_CHOICES: Choice<WhenEmpty>[] = [
  { value: "remove_section", text: "Remove the whole section" },
  {
    value: "keep_heading_blank_row",
    text: "Keep the heading and leave a blank row",
  },
];

function FieldChoice({
  field,
  choices,
  busy,
  onChooseField,
}: { field: ReviewField } & TemplateReviewViewProps) {
  return (
    <fieldset className={styles.field}>
      <legend>{field.label}</legend>
      <p className={styles.source}>{sourceText(field.source)}</p>
      <p className={styles.hint}>If the CV has no value:</p>
      {FIELD_CHOICES.map((choice) => (
        <label key={choice.value}>
          <input
            type="radio"
            name={`field-${field.key}`}
            value={choice.value}
            checked={choices.fields[field.key] === choice.value}
            onChange={() => onChooseField(field.key, choice.value)}
            disabled={busy}
          />{" "}
          {choice.text}
          {field.when_missing === choice.value && <SuggestedMarker />}
        </label>
      ))}
      <p className={styles.hint}>If the CV says it does not apply:</p>
      <label>
        <input
          type="radio"
          name={`na-${field.key}`}
          value="not_applicable"
          checked
          disabled
          readOnly
        />{" "}
        Remove the line. This cannot be changed.
      </label>
    </fieldset>
  );
}

/** Hover-only help: the word is already read by screen readers as part of the label. */
function SuggestedMarker() {
  return (
    <Tooltip
      text="The choice the system recommends. You can pick another."
      interactive
    >
      <span className={styles.suggested}>Suggested</span>
    </Tooltip>
  );
}

function SectionChoice({
  section,
  depth = 0,
  choices,
  busy,
  onChooseSection,
  ...rest
}: {
  section: ReviewSection;
  /** 0 for a top-level section; nested ones get a smaller heading. */
  depth?: number;
} & TemplateReviewViewProps) {
  const props = { choices, busy, onChooseSection, ...rest };
  const Heading = depth === 0 ? "h3" : "h4";
  return (
    <section className={styles.section}>
      <Heading>{section.label}</Heading>
      <fieldset className={styles.field}>
        <legend>If the CV has nothing for {section.label}</legend>
        {SECTION_CHOICES.map((choice) => (
          <label key={choice.value}>
            <input
              type="radio"
              name={`section-${section.key}`}
              value={choice.value}
              checked={choices.sections[section.key] === choice.value}
              onChange={() => onChooseSection(section.key, choice.value)}
              disabled={busy}
            />{" "}
            {choice.text}
            {section.when_empty === choice.value && <SuggestedMarker />}
          </label>
        ))}
      </fieldset>
      {section.fields.map((field) => (
        <FieldChoice key={field.key} field={field} {...props} />
      ))}
      {section.sections.map((nested) => (
        <div key={nested.key} className={styles.nested}>
          <SectionChoice section={nested} depth={depth + 1} {...props} />
        </div>
      ))}
    </section>
  );
}
