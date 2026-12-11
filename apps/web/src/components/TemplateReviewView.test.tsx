import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  suggestedChoices,
  type Choices,
  type ReviewTree,
  type TemplateReview,
} from "../lib/templates";
import { TemplateReviewView } from "./TemplateReviewView";

const ID = "11111111-1111-1111-1111-111111111111";

const field = (
  key: string,
  label: string,
  when_missing: "remove_line" | "keep_label_blank",
  source = "cv",
) => ({ key, label, source, when_missing });

const TREE: ReviewTree = {
  fields: [
    field("name", "Candidate name", "keep_label_blank"),
    field("family", "Family status", "remove_line"),
  ],
  sections: [
    {
      key: "career",
      label: "Career",
      when_empty: "remove_section",
      fields: [field("company", "Company", "remove_line")],
      sections: [
        {
          key: "positions",
          label: "Positions",
          when_empty: "keep_heading_blank_row",
          fields: [field("title", "Position title", "keep_label_blank")],
          sections: [],
        },
      ],
    },
  ],
  field_count: 4,
  section_count: 2,
  warnings: ["Check the date line"],
};

const pending = (tree: ReviewTree = TREE): TemplateReview => ({
  id: ID,
  status: "pending_review",
  note: null,
  tree,
});

type Options = {
  review?: TemplateReview | null;
  problem?: string;
  choices?: Choices;
  dialog?: "confirm" | "cancel" | null;
  busy?: boolean;
  error?: string;
  finished?:
    { kind: "confirmed"; number: number | null } | { kind: "cancelled" };
  selected?: string;
  preview?: "with" | "without";
};

function render(options: Options = {}) {
  const review = options.review === undefined ? pending() : options.review;
  return renderToStaticMarkup(
    <TemplateReviewView
      id={ID}
      review={review}
      problem={options.problem}
      choices={options.choices ?? suggestedChoices(review?.tree ?? TREE)}
      dialog={options.dialog ?? null}
      busy={options.busy ?? false}
      error={options.error}
      finished={options.finished}
      selected={options.selected ?? null}
      preview={options.preview ?? "with"}
      previewBody="{}"
      onSelect={() => {}}
      onPreview={() => {}}
      onReset={() => {}}
      onChooseField={() => {}}
      onChooseSection={() => {}}
      onDialog={() => {}}
      onConfirm={() => {}}
      onCancel={() => {}}
      onRetry={() => {}}
    />,
  );
}

const count = (html: string, text: string) => html.split(text).length - 1;

/** The radio input with this name and value, whatever order its attributes are written in. */
function radio(html: string, name: string, value: string) {
  const tags = html.match(/<input[^>]*>/g) ?? [];
  return tags.find(
    (tag) => tag.includes(`name="${name}"`) && tag.includes(`value="${value}"`),
  );
}

const isChecked = (tag: string | undefined) =>
  tag?.includes('checked=""') ?? false;

describe("TemplateReviewView before the review", () => {
  it("says it is loading", () => {
    const html = render({ review: null });
    expect(html).toContain("Loading");
    expect(html).toContain('aria-hidden="true"'); // the spinner
  });

  it("explains the wait while the template is analyzed", () => {
    const html = render({
      review: { id: ID, status: "analyzing", note: null, tree: null },
    });
    expect(html).toContain("Analysing the template");
    expect(html).toContain("this can take several minutes");
    expect(html).toContain('aria-live="polite"');
    expect(html).toContain('aria-busy="true"');
    expect(html).not.toContain('type="radio"');
  });

  it("shows the message for a failed analysis, never the code", () => {
    const html = render({
      review: {
        id: ID,
        status: "failed",
        note: "TEMPLATE_NOT_UNDERSTOOD",
        tree: null,
      },
    });
    expect(html).toContain("couldn&#x27;t identify where the data goes");
    expect(html).not.toContain("TEMPLATE_NOT_UNDERSTOOD");
    expect(html).toContain('href="/templates"');
    expect(html).toContain("Upload another template");
  });

  it("offers to retry a failed analysis next to uploading another template", () => {
    const html = render({
      review: {
        id: ID,
        status: "failed",
        note: "TEMPLATE_NOT_UNDERSTOOD",
        tree: null,
      },
    });
    expect(html).toContain("Retry analysis");
    expect(html).not.toMatch(/<button[^>]*disabled/);
  });

  it("turns the retry button off while the request is pending", () => {
    const html = render({
      review: {
        id: ID,
        status: "failed",
        note: "TEMPLATE_NOT_UNDERSTOOD",
        tree: null,
      },
      busy: true,
    });
    expect(html).toMatch(/<button[^>]*disabled/);
  });

  it("shows the message for a failed retry", () => {
    const html = render({
      review: {
        id: ID,
        status: "failed",
        note: "TEMPLATE_NOT_UNDERSTOOD",
        tree: null,
      },
      error: "INVALID_STATE",
    });
    expect(html).toContain('role="alert"');
    expect(html).toContain("is in use or has changed");
  });

  it("shows a message when the template could not be loaded", () => {
    const html = render({ review: null, problem: "NOT_FOUND" });
    expect(html).toContain('role="alert"');
    expect(html).toContain("find that template");
  });

  it("says a cancelled template is closed", () => {
    expect(
      render({
        review: { id: ID, status: "cancelled", note: null, tree: null },
      }),
    ).toContain("This template was discarded.");
  });

  it("shows the uploaded document while it is analyzed", () => {
    const html = render({
      review: { id: ID, status: "analyzing", note: null, tree: null },
    });
    expect(html).toContain('aria-label="The uploaded template"');
  });
});

describe("TemplateReviewView review", () => {
  const position = field(
    "job",
    "Job title",
    "remove_line",
    "position.job_title",
  );

  it("summarizes what was found in plain words", () => {
    expect(render()).toContain("We found 4 fields in 2 sections.");
  });

  it("lists every field and section in document order, nested ones too", () => {
    const html = render();
    const at = [
      "Cover and header",
      "Candidate name",
      "Family status",
      "Career",
      "Company",
      "Positions",
      "Position title",
    ].map((label) => html.indexOf(`>${label}<`));
    expect(at).not.toContain(-1);
    expect(at).toEqual([...at].sort((a, b) => a - b));
  });

  it("has no Cover and header group when every field is inside a section", () => {
    const html = render({ review: pending({ ...TREE, fields: [] }) });
    expect(html).not.toContain("Cover and header");
  });

  it("shows the warnings, escaped", () => {
    const html = render({
      review: pending({ ...TREE, warnings: ["<img src=x> looks odd"] }),
    });
    expect(html).toContain("Things to check");
    expect(html).toContain("&lt;img src=x&gt; looks odd");
    expect(html).not.toContain("<img");
  });

  it("hides the warnings block when there are none", () => {
    expect(
      render({ review: pending({ ...TREE, warnings: [] }) }),
    ).not.toContain("Things to check");
  });

  it("offers one choice of two per element, starting at the suggestion", () => {
    const html = render();
    expect(count(html, 'type="radio"')).toBe(12); // 4 fields and 2 sections
    expect(isChecked(radio(html, "choice-name", "keep_label_blank"))).toBe(
      true,
    );
    expect(isChecked(radio(html, "choice-name", "remove_line"))).toBe(false);
    expect(isChecked(radio(html, "choice-career", "remove_section"))).toBe(
      true,
    );
    expect(
      isChecked(radio(html, "choice-positions", "keep_heading_blank_row")),
    ).toBe(true);
    expect(html).not.toContain(">Changed<");
  });

  it("names each choice for screen readers", () => {
    expect(render()).toContain("If a CV has no value for Family status");
  });

  it("marks only what the Manager changed, and counts it", () => {
    const choices = suggestedChoices(TREE);
    choices.fields.family = "keep_label_blank";
    choices.sections.career = "keep_heading_blank_row";

    const html = render({ choices });

    expect(isChecked(radio(html, "choice-family", "keep_label_blank"))).toBe(
      true,
    );
    expect(count(html, ">Changed<")).toBe(2);
    expect(html).toContain("2 changed from our suggestion");
  });

  it("asks nothing about a value that every report has", () => {
    const html = render({
      review: pending({ ...TREE, fields: [position, ...TREE.fields] }),
    });
    expect(html).toContain("Always filled in (1)");
    expect(html).toContain("From the position: job title");
    expect(radio(html, "choice-job", "remove_line")).toBeUndefined();
  });

  it("still offers the sample as a download", () => {
    expect(render()).toContain(`href="/api/templates/${ID}/sample"`);
  });

  it("has Use and Discard buttons and no dialog until one is pressed", () => {
    const html = render();
    expect(html).toContain("Use this template");
    expect(html).toContain(">Discard<");
    expect(html).not.toContain('role="alertdialog"');
  });
});

describe("TemplateReviewView caption", () => {
  it("says what the document shows for the selected element and its choice", () => {
    const choices = suggestedChoices(TREE);
    const caption = (selected: string, preview: "with" | "without") =>
      render({ selected, preview, choices });
    expect(caption("family", "with")).toContain("when the CV has it");
    expect(caption("family", "without")).toContain("Family status is left out");
    expect(caption("name", "without")).toContain("with an empty space");
    expect(caption("career", "without")).toContain(
      "The whole Career section is left out",
    );
  });

  it("offers the sample without a value only once an element is selected", () => {
    const withoutValue = (html: string) =>
      /<button[^>]*>Without value</.exec(html)?.[0];
    expect(withoutValue(render())).toContain("disabled");
    expect(withoutValue(render({ selected: "family" }))).not.toContain(
      "disabled",
    );
  });
});

describe("TemplateReviewView of a confirmed template", () => {
  const html = render({ review: { ...pending(), status: "confirmed" } });

  it("shows the document and the choices in force, with nothing to change", () => {
    expect(html).toContain('aria-label="Sample report preview"');
    expect(html).toContain("Hidden");
    expect(html).toContain("Left blank");
    expect(html).not.toContain('type="radio"');
    expect(html).not.toContain("Use this template");
    expect(html).not.toContain(">Discard<");
  });
});

describe("TemplateReviewView dialogs", () => {
  it("asks before using the template and says what changes", () => {
    const html = render({ dialog: "confirm" });
    expect(html).toContain('role="alertdialog"');
    expect(html).toContain("Yes, use this template");
    expect(html).toContain("Go back");
    expect(html).toContain("keep the template they started with");
  });

  it("asks before discarding and says the file is deleted", () => {
    const html = render({ dialog: "cancel" });
    expect(html).toContain('role="alertdialog"');
    expect(html).toContain("Yes, discard it");
    expect(html).toContain("deleted");
  });

  it("turns the buttons off while saving", () => {
    const html = render({ dialog: "confirm", busy: true });
    expect(count(html, "disabled")).toBeGreaterThanOrEqual(2);
  });

  it("shows the message for a failed confirm", () => {
    const html = render({ dialog: "confirm", error: "INVALID_STATE" });
    expect(html).toContain('role="alert"');
    expect(html).toContain("is in use or has changed");
  });
});

describe("TemplateReviewView when done", () => {
  it("says the template is in use, with its number", () => {
    const html = render({ finished: { kind: "confirmed", number: 3 } });
    expect(html).toContain("Template version 3 is now in use.");
    expect(html).toContain('href="/positions"');
    expect(html).not.toContain('type="radio"');
  });

  it("says a discarded template is gone", () => {
    const html = render({ finished: { kind: "cancelled" } });
    expect(html).toContain("This template was discarded.");
    expect(html).toContain('href="/templates"');
  });
});

describe("TemplateReviewView escaping", () => {
  it("escapes labels", () => {
    const html = render({
      review: pending({
        ...TREE,
        fields: [field("x", "<b>bold</b>", "remove_line")],
      }),
      choices: { fields: { x: "remove_line" }, sections: {} },
    });
    expect(html).not.toContain("<b>");
  });
});

describe("TemplateReviewView while saving", () => {
  it("shows the working word on the buttons", () => {
    expect(render({ dialog: "confirm", busy: true })).toContain("Confirming…");
    expect(render({ dialog: "cancel", busy: true })).toContain("Discarding…");
    expect(render({ dialog: "confirm" })).not.toContain("Confirming…");
  });
});
