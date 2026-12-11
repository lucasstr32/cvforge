import {
  alwaysFilled,
  changeCount,
  isAlwaysFilled,
  sourceText,
  type Choices,
  type ReviewField,
  type ReviewSection,
  type ReviewTree,
  type WhenEmpty,
  type WhenMissing,
} from "../lib/templates";
import styles from "./ReviewList.module.css";
import { Icon } from "./ui/Icon";

export type ReviewListProps = {
  tree: ReviewTree;
  choices: Choices;
  /** The key of the element highlighted in the document. */
  selected: string | null;
  busy: boolean;
  /** A template already in use is shown as it is, with nothing to choose. */
  readOnly: boolean;
  onSelect: (key: string) => void;
  onChooseField: (key: string, value: WhenMissing) => void;
  onChooseSection: (key: string, value: WhenEmpty) => void;
  onReset: () => void;
};

/** The elements of the template, in document order, with one choice each. */
export function ReviewList(props: ReviewListProps) {
  const { tree, choices, readOnly } = props;
  const changed = changeCount(tree, choices);
  const fixed = alwaysFilled(tree);
  const loose = tree.fields.filter((field) => !isAlwaysFilled(field));
  return (
    <section className={styles.panel} aria-labelledby="elements-title">
      <div className={styles.head}>
        <h2 id="elements-title">If a CV has no value…</h2>
        <p className="muted">
          <strong>Hide</strong> takes the line or the section out.{" "}
          <strong>Leave blank</strong> keeps its title with an empty space.
        </p>
        {!readOnly && (
          <div className={styles.changes}>
            <span className="muted" aria-live="polite">
              {changed === 0
                ? "These are our suggestions."
                : `${changed} changed from our suggestion.`}
            </span>
            <button
              type="button"
              onClick={props.onReset}
              disabled={changed === 0 || props.busy}
            >
              Reset
            </button>
          </div>
        )}
      </div>

      {tree.warnings.length > 0 && (
        <div className={styles.warnings}>
          <h3>
            <Icon name="warning" size={16} />
            Things to check
          </h3>
          <ul>
            {tree.warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      {loose.length > 0 && (
        <div className={styles.group}>
          <h3 className={styles.groupTitle}>Cover and header</h3>
          {loose.map((field) => (
            <FieldRow key={field.key} field={field} depth={0} {...props} />
          ))}
        </div>
      )}
      {tree.sections.map((section) => (
        <div key={section.key} className={styles.group}>
          <SectionRows section={section} depth={0} {...props} />
        </div>
      ))}

      {fixed.length > 0 && (
        <details className={styles.group}>
          <summary>Always filled in ({fixed.length})</summary>
          {fixed.map((field) => (
            <div key={field.key} className={styles.row}>
              <ElementButton
                element={field}
                note={sourceText(field.source)}
                {...props}
              />
            </div>
          ))}
        </details>
      )}
    </section>
  );
}

function SectionRows({
  section,
  depth,
  ...props
}: { section: ReviewSection; depth: number } & ReviewListProps) {
  return (
    <>
      <Row
        element={section}
        depth={depth}
        strong
        value={props.choices.sections[section.key]}
        suggested={section.when_empty}
        options={["remove_section", "keep_heading_blank_row"]}
        onChoose={(value) => props.onChooseSection(section.key, value)}
        {...props}
      />
      {section.fields
        .filter((field) => !isAlwaysFilled(field))
        .map((field) => (
          <FieldRow
            key={field.key}
            field={field}
            depth={depth + 1}
            {...props}
          />
        ))}
      {section.sections.map((nested) => (
        <SectionRows
          key={nested.key}
          section={nested}
          depth={depth + 1}
          {...props}
        />
      ))}
    </>
  );
}

function FieldRow({
  field,
  depth,
  ...props
}: { field: ReviewField; depth: number } & ReviewListProps) {
  return (
    <Row
      element={field}
      depth={depth}
      value={props.choices.fields[field.key]}
      suggested={field.when_missing}
      options={["remove_line", "keep_label_blank"]}
      onChoose={(value) => props.onChooseField(field.key, value)}
      {...props}
    />
  );
}

type RowProps<V extends string> = ReviewListProps & {
  element: { key: string; label: string };
  depth: number;
  strong?: boolean;
  value: V;
  suggested: V;
  /** What "Hide" and "Leave blank" mean for this kind of element. */
  options: [hide: V, blank: V];
  onChoose: (value: V) => void;
};

function Row<V extends string>(props: RowProps<V>) {
  const { element, value, suggested, options, readOnly } = props;
  const [hide] = options;
  const changed = value !== suggested;
  return (
    <div
      className={styles.row}
      data-selected={props.selected === element.key || undefined}
      style={{ paddingLeft: `${0.5 + props.depth}rem` }}
    >
      <ElementButton
        {...props}
        note={changed ? "Changed" : undefined}
        strong={props.strong}
      />
      {readOnly ? (
        <span className="badge">
          {value === hide ? "Hidden" : "Left blank"}
        </span>
      ) : (
        <fieldset className={styles.choice} disabled={props.busy}>
          <legend className={styles.hiddenText}>
            If a CV has no value for {element.label}
          </legend>
          {options.map((option) => (
            <label key={option}>
              <input
                type="radio"
                name={`choice-${element.key}`}
                value={option}
                checked={value === option}
                onChange={() => props.onChoose(option)}
              />
              <span>{option === hide ? "Hide" : "Leave blank"}</span>
            </label>
          ))}
        </fieldset>
      )}
    </div>
  );
}

/** The name of the element. Pressing it finds the element in the document. */
function ElementButton({
  element,
  note,
  strong = false,
  selected,
  onSelect,
}: Pick<ReviewListProps, "selected" | "onSelect"> & {
  element: { key: string; label: string };
  note?: string;
  strong?: boolean;
}) {
  return (
    <button
      type="button"
      className={styles.element}
      aria-pressed={selected === element.key}
      title={element.label}
      onClick={() => onSelect(element.key)}
    >
      <span className={`truncate ${strong ? styles.strong : ""}`}>
        {element.label}
      </span>
      {note !== undefined && <span className={styles.note}>{note}</span>}
    </button>
  );
}
