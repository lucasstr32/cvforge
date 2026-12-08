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
    expect(html).toContain("already confirmed or cancelled");
  });

  it("shows a message when the template could not be loaded", () => {
    const html = render({ review: null, problem: "NOT_FOUND" });
    expect(html).toContain('role="alert"');
    expect(html).toContain("find that template");
  });

  it("says a cancelled or confirmed template is closed", () => {
    expect(
      render({
        review: { id: ID, status: "cancelled", note: null, tree: null },
      }),
    ).toContain("This template was discarded.");
    expect(
      render({
        review: { id: ID, status: "confirmed", note: null, tree: null },
      }),
    ).toContain("This template was already confirmed.");
  });
});

describe("TemplateReviewView review", () => {
  it("summarizes what was found in plain words", () => {
    const html = render();
    expect(html).toContain("We found 4 fields in 2 sections.");
    expect(html).toContain("A field is one piece of information");
  });

  it("lists every field and section, nested ones too, with where each comes from", () => {
    const html = render({
      review: pending({
        ...TREE,
        fields: [
          field("job", "Job title", "remove_line", "position.job_title"),
          ...TREE.fields,
        ],
      }),
    });
    for (const label of [
      "Candidate name",
      "Family status",
      "Career",
      "Company",
      "Positions",
      "Position title",
    ]) {
      expect(html).toContain(label);
    }
    expect(html).toContain("From the CV");
    expect(html).toContain("From the position: job title");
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

  it("offers a remove-or-keep choice per field and section, with the suggestion marked", () => {
    const html = render();
    expect(isChecked(radio(html, "field-name", "keep_label_blank"))).toBe(true);
    expect(isChecked(radio(html, "field-family", "remove_line"))).toBe(true);
    expect(isChecked(radio(html, "section-career", "remove_section"))).toBe(
      true,
    );
    expect(
      isChecked(radio(html, "section-positions", "keep_heading_blank_row")),
    ).toBe(true);
    // 4 fields and 2 sections, one suggested option each.
    expect(count(html, "Suggested")).toBe(6);
  });

  it("follows the Manager's choice and still marks the original suggestion", () => {
    const choices = suggestedChoices(TREE);
    choices.fields.family = "keep_label_blank";

    const html = render({ choices });

    expect(isChecked(radio(html, "field-family", "keep_label_blank"))).toBe(
      true,
    );
    expect(isChecked(radio(html, "field-family", "remove_line"))).toBe(false);
    expect(count(html, "Suggested")).toBe(6);
  });

  it("shows the not-applicable case as a fixed, disabled Remove with a note", () => {
    const html = render();
    expect(count(html, 'value="not_applicable"')).toBe(4);
    const fixed = radio(html, "na-family", "not_applicable");
    expect(isChecked(fixed)).toBe(true);
    expect(fixed).toContain('disabled=""');
    expect(html).toContain("This cannot be changed");
  });

  it("summarizes what will be left out when a CV has nothing for it", () => {
    const html = render();
    const summary = html.slice(html.indexOf("What will be left out"));
    expect(summary).toContain("Family status");
    expect(summary).toContain("Company");
    expect(summary).toContain("Career");
    expect(summary).not.toContain("Candidate name");
  });

  it("updates that summary from the Manager's choices", () => {
    const choices = suggestedChoices(TREE);
    choices.fields.family = "keep_label_blank";
    choices.sections.career = "keep_heading_blank_row";

    const html = render({ choices });
    const summary = html.slice(html.indexOf("What will be left out"));

    expect(summary).not.toContain("Family status");
    expect(summary).toContain("Company");
    expect(summary).not.toContain("Career");
  });

  it("says so when nothing will be left out", () => {
    const choices = suggestedChoices(TREE);
    for (const key of Object.keys(choices.fields))
      choices.fields[key] = "keep_label_blank";
    for (const key of Object.keys(choices.sections))
      choices.sections[key] = "keep_heading_blank_row";

    expect(render({ choices })).toContain("Nothing will be left out");
  });

  it("links the sample report and says what it is", () => {
    const html = render();
    expect(html).toContain(`href="/api/templates/${ID}/sample"`);
    expect(html).toContain("Download a sample report");
    expect(html).toContain("made-up values");
  });

  it("has Confirm and Discard buttons and no dialog until one is pressed", () => {
    const html = render();
    expect(html).toContain("Use this template");
    expect(html).toContain("Discard this template");
    expect(html).not.toContain('role="alertdialog"');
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
    expect(html).toContain("already confirmed or cancelled");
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

describe("TemplateReviewView cards", () => {
  it("puts the fields outside any section in a Cover and header card, first", () => {
    const html = render();
    expect(html).toContain("Cover and header");
    expect(html.indexOf("Cover and header")).toBeLessThan(
      html.indexOf("Candidate name"),
    );
    expect(html.indexOf("Candidate name")).toBeLessThan(html.indexOf("Career"));
  });

  it("has no Cover and header card when every field is inside a section", () => {
    const html = render({ review: pending({ ...TREE, fields: [] }) });
    expect(html).not.toContain("Cover and header");
  });

  it("gives each section its own card with a heading, nested ones a smaller one", () => {
    const html = render();
    expect(html).toMatch(/<h3[^>]*>Career<\/h3>/);
    expect(html).toMatch(/<h4[^>]*>Positions<\/h4>/);
  });

  it("shows the working word on the buttons while a dialog saves", () => {
    expect(render({ dialog: "confirm", busy: true })).toContain("Confirming…");
    expect(render({ dialog: "cancel", busy: true })).toContain("Discarding…");
    expect(render({ dialog: "confirm" })).not.toContain("Confirming…");
  });
});
