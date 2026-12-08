import { describe, expect, it } from "vitest";
import {
  MAX_TEMPLATE_BYTES,
  changesFrom,
  checkTemplateFile,
  suggestedChoices,
  sourceText,
  templateMessage,
  treeSummary,
  whatWillBeRemoved,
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

describe("whatWillBeRemoved", () => {
  it("lists the labels that are removed when empty, in document order", () => {
    expect(whatWillBeRemoved(TREE, suggestedChoices(TREE))).toEqual({
      fields: ["Family status", "Company"],
      sections: ["Career"],
    });
  });

  it("follows the Manager's choices", () => {
    const choices = suggestedChoices(TREE);
    choices.fields.family = "keep_label_blank";
    choices.fields.name = "remove_line";
    choices.sections.career = "keep_heading_blank_row";

    expect(whatWillBeRemoved(TREE, choices)).toEqual({
      fields: ["Candidate name", "Company"],
      sections: [],
    });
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
