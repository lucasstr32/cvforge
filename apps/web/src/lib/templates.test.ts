import { describe, expect, it } from "vitest";
import {
  dayOf,
  minuteOf,
  isStoppedTemplate,
  orderVersions,
  splitVersions,
  stateOf,
  stopTemplateMessage,
  templateTitle,
  MAX_TEMPLATE_BYTES,
  alwaysFilled,
  changeCount,
  changesFrom,
  checkTemplateFile,
  elementOf,
  suggestedChoices,
  sourceText,
  templateMessage,
  treeSummary,
  type ReviewTree,
} from "./templates";

const field = (
  key: string,
  label: string,
  when_missing: "remove_line" | "keep_label_blank",
  source = "cv",
) => ({ key, label, source, when_missing });

// Two root fields, a section with a field and a nested section with a field.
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
  warnings: [],
};

describe("treeSummary", () => {
  it("counts fields and sections in plain words", () => {
    expect(treeSummary(TREE)).toBe("We found 4 fields in 2 sections.");
  });

  it("uses the singular for one", () => {
    expect(treeSummary({ ...TREE, field_count: 1, section_count: 1 })).toBe(
      "We found 1 field in 1 section.",
    );
  });

  it("does not mention sections when there are none", () => {
    expect(treeSummary({ ...TREE, field_count: 3, section_count: 0 })).toBe(
      "We found 3 fields.",
    );
  });
});

describe("choices", () => {
  it("starts from the analyzer's suggestion, including nested ones", () => {
    expect(suggestedChoices(TREE)).toEqual({
      fields: {
        name: "keep_label_blank",
        family: "remove_line",
        company: "remove_line",
        title: "keep_label_blank",
      },
      sections: {
        career: "remove_section",
        positions: "keep_heading_blank_row",
      },
    });
  });

  it("sends nothing when the Manager changed nothing", () => {
    expect(changesFrom(TREE, suggestedChoices(TREE))).toEqual({
      fields: {},
      sections: {},
    });
  });

  it("sends only what differs from the suggestion", () => {
    const choices = suggestedChoices(TREE);
    choices.fields.family = "keep_label_blank";
    choices.sections.career = "keep_heading_blank_row";

    expect(changesFrom(TREE, choices)).toEqual({
      fields: { family: "keep_label_blank" },
      sections: { career: "keep_heading_blank_row" },
    });
  });
});

describe("elements", () => {
  const tree: ReviewTree = {
    ...TREE,
    fields: [
      field("job", "Job title", "remove_line", "position.job_title"),
      field("mail", "Contact", "remove_line", "position.consultant_email"),
      ...TREE.fields,
    ],
  };

  it("knows which values every report has; the consultant's email may be missing", () => {
    expect(alwaysFilled(tree).map((f) => f.key)).toEqual(["job"]);
  });

  it("finds a nested field or section and says what its choice does", () => {
    const choices = suggestedChoices(tree);
    expect(elementOf(tree, choices, "title")).toEqual({
      key: "title",
      label: "Position title",
      outcome: "blank",
      kind: "field",
    });
    expect(elementOf(tree, choices, "career")).toMatchObject({
      outcome: "hidden",
      kind: "section",
    });
    choices.sections.career = "keep_heading_blank_row";
    expect(elementOf(tree, choices, "career")?.outcome).toBe("blank");
  });

  it("has no outcome for a value that is always there, and nothing for an unknown key", () => {
    const choices = suggestedChoices(tree);
    expect(elementOf(tree, choices, "job")?.outcome).toBeNull();
    expect(elementOf(tree, choices, "nope")).toBeNull();
    expect(elementOf(tree, choices, null)).toBeNull();
  });

  it("counts the choices that differ from the suggestion", () => {
    const choices = suggestedChoices(tree);
    expect(changeCount(tree, choices)).toBe(0);
    choices.fields.name = "remove_line";
    choices.sections.career = "keep_heading_blank_row";
    expect(changeCount(tree, choices)).toBe(2);
  });
});

describe("sourceText", () => {
  it.each([
    ["cv", "From the CV"],
    ["position.job_title", "From the position: job title"],
    ["position.hiring_company", "From the position: hiring company"],
    ["system.report_date", "The date the report is made"],
    ["position.consultant_email", "The email of the consultant"],
  ])("says where %s comes from", (source, text) => {
    expect(sourceText(source)).toBe(text);
  });

  it("has a fallback for a source it does not know", () => {
    expect(sourceText("something.new")).toBe("Filled in automatically");
  });
});

describe("templateMessage", () => {
  it("says the file is over 5 MB when the request is too large", () => {
    expect(templateMessage("REQUEST_TOO_LARGE")).toBe(
      "This file is larger than 5 MB. Please upload a smaller template.",
    );
  });

  it("gives the documented message for the template codes", () => {
    expect(templateMessage("TEMPLATE_NOT_UNDERSTOOD")).toBe(
      "We couldn't identify where the data goes in this template. Check it and upload again.",
    );
    expect(templateMessage("TEMPLATE_REJECTED")).toContain("macros");
    expect(templateMessage("INVALID_STATE")).toContain("Reload");
    expect(templateMessage("AI_DAILY_LIMIT")).toBe(
      "The daily AI limit has been reached. Please upload the template again tomorrow.",
    );
  });

  it("gives the generic message to an unknown code or to text", () => {
    const generic = "Something went wrong. Please try again.";
    expect(templateMessage("WHATEVER")).toBe(generic);
    expect(templateMessage(undefined)).toBe(generic);
    expect(templateMessage("<script>")).toBe(generic);
  });
});

describe("checkTemplateFile", () => {
  const info = (name: string, size = 100) => ({ name, size, type: "" });

  it("accepts a .docx", () => {
    expect(checkTemplateFile(info("template.DOCX"))).toBeUndefined();
  });

  it("refuses other files and old Word formats", () => {
    expect(checkTemplateFile(info("template.pdf"))).toBe("UNSUPPORTED_FILE");
    expect(checkTemplateFile(info("template.doc"))).toBe("UNSUPPORTED_FILE");
    expect(checkTemplateFile(info("template.docm"))).toBe("UNSUPPORTED_FILE");
  });

  it("refuses a file over 5 MB", () => {
    expect(checkTemplateFile(info("t.docx", MAX_TEMPLATE_BYTES + 1))).toBe(
      "FILE_TOO_LARGE",
    );
    expect(
      checkTemplateFile(info("t.docx", MAX_TEMPLATE_BYTES)),
    ).toBeUndefined();
  });
});

describe("templateTitle", () => {
  it("prefers the name", () => {
    expect(
      templateTitle({
        name: "Sales",
        number: 3,
        uploaded_at: "2026-01-02T10:05:00Z",
      }),
    ).toBe("Sales");
  });

  it("falls back to the version number, then to the minute of the upload", () => {
    expect(templateTitle({ name: null, number: 3 })).toBe("Version 3");
    expect(
      templateTitle({
        name: null,
        number: null,
        uploaded_at: "2026-01-02T10:05:00Z",
      }),
    ).toBe("Template uploaded 2 Jan 2026, 10:05 UTC");
  });

  it("treats an empty name as none", () => {
    expect(templateTitle({ name: "", number: 2 })).toBe("Version 2");
  });
});

describe("a stopped template", () => {
  it("is a failed one whose note is STOPPED, and no other", () => {
    expect(isStoppedTemplate({ status: "failed", note: "STOPPED" })).toBe(true);
    expect(isStoppedTemplate({ status: "failed", note: "AI_BUSY" })).toBe(
      false,
    );
    expect(isStoppedTemplate({ status: "analyzing", note: "STOPPED" })).toBe(
      false,
    );
  });

  it("has its own words for an analysis that already finished", () => {
    expect(stopTemplateMessage("INVALID_STATE")).toBe(
      "This analysis has already finished. Refresh the page.",
    );
    expect(stopTemplateMessage("FORBIDDEN")).toBe(
      "Your role doesn't allow this action.",
    );
  });
});

describe("the message for refused details", () => {
  it("states the limits", () => {
    expect(templateMessage("INVALID_INPUT")).toBe(
      "The name can have up to 80 characters and the description up to 200.",
    );
  });
});

describe("dayOf and minuteOf", () => {
  it("write a dash for a missing date", () => {
    expect(dayOf(null)).toBe("–");
    expect(minuteOf(null)).toBe("–");
  });

  it("use the readable formats", () => {
    expect(dayOf("2026-01-02T10:05:00Z")).toBe("2 Jan 2026");
    expect(minuteOf("2026-01-02T10:05:00Z")).toBe("2 Jan 2026, 10:05 UTC");
  });
});

describe("stateOf", () => {
  const base = { status: "confirmed", note: null, in_use: false };

  it.each([
    [{ ...base, in_use: true }, "in_use", "badgeBrand", "In use"],
    [base, "not_in_use", "", "Not in use"],
    [
      { ...base, status: "pending_review" },
      "ready",
      "badgeReady",
      "Ready to review",
    ],
    [{ ...base, status: "analyzing" }, "analysing", "", "Analysing…"],
    [
      { ...base, status: "failed", note: "AI_BUSY" },
      "failed",
      "badgeFailed",
      "Couldn't be read",
    ],
    [
      { ...base, status: "failed", note: null },
      "failed",
      "badgeFailed",
      "Couldn't be read",
    ],
    [{ ...base, status: "failed", note: "STOPPED" }, "stopped", "", "Stopped"],
  ])("names %j", (version, kind, badge, text) => {
    expect(stateOf(version)).toEqual({ kind, badge, text });
  });
});

describe("orderVersions", () => {
  const v = (id: string, uploaded_at: string | null, in_use = false) => ({
    id,
    uploaded_at,
    in_use,
  });

  it("puts the version in use first, then the newest upload first", () => {
    const list = [
      v("old", "2026-01-01T10:00:00Z"),
      v("new", "2026-03-01T10:00:00Z"),
      v("used", "2026-02-01T10:00:00Z", true),
      v("mid", "2026-02-15T10:00:00Z"),
    ];
    expect(orderVersions(list).map((x) => x.id)).toEqual([
      "used",
      "new",
      "mid",
      "old",
    ]);
  });

  it("keeps the version in use first even when it is the newest, and leaves the input alone", () => {
    const list = [
      v("a", "2026-01-01T10:00:00Z"),
      v("b", "2026-05-01T10:00:00Z", true),
    ];
    expect(orderVersions(list).map((x) => x.id)).toEqual(["b", "a"]);
    expect(list.map((x) => x.id)).toEqual(["a", "b"]);
  });
});

describe("splitVersions", () => {
  const v = (id: string, status: string, note: string | null = null) => ({
    id,
    status,
    note,
    in_use: false,
  });

  it("sets apart the templates that failed or were stopped, keeping the order", () => {
    const { reviewable, unanalysed } = splitVersions([
      v("a", "confirmed"),
      v("f", "failed", "AI_BUSY"),
      v("r", "pending_review"),
      v("s", "failed", "STOPPED"),
      v("w", "analyzing"),
    ]);
    expect(reviewable.map((x) => x.id)).toEqual(["a", "r", "w"]);
    expect(unanalysed.map((x) => x.id)).toEqual(["f", "s"]);
  });
});
