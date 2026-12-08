/**
 * What the template pages know: the shape of the review the API returns, the checks done before
 * an upload, the choices a Manager makes, and the plain-language texts. No server-only code
 * here: the browser uses this file. The API checks everything again.
 */
export const MAX_TEMPLATE_BYTES = 5 * 1024 * 1024;

export type WhenMissing = "remove_line" | "keep_label_blank";
export type WhenEmpty = "remove_section" | "keep_heading_blank_row";

export type ReviewField = {
  key: string;
  label: string;
  source: string;
  when_missing: WhenMissing;
};

export type ReviewSection = {
  key: string;
  label: string;
  when_empty: WhenEmpty;
  fields: ReviewField[];
  sections: ReviewSection[];
};

export type ReviewTree = {
  fields: ReviewField[];
  sections: ReviewSection[];
  field_count: number;
  section_count: number;
  warnings: string[];
};

export type TemplateReview = {
  id: string;
  status: string;
  /** An error code when the analysis failed. */
  note: string | null;
  /** Null until the analysis has finished. */
  tree: ReviewTree | null;
};

/** One row of the versions table: a confirmed version. */
export type TemplateVersion = {
  id: string;
  number: number | null;
  status: string;
  note: string | null;
  /** The sign-in object id of the person: no names are stored. */
  uploaded_by: string;
  uploaded_at: string | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
  in_use: boolean;
};

/** What the Manager has chosen, by key. It starts as the analyzer's suggestion. */
export type Choices = {
  fields: Record<string, WhenMissing>;
  sections: Record<string, WhenEmpty>;
};

export type FileInfo = { name: string; size: number; type: string };

export function checkTemplateFile(
  file: FileInfo,
): "UNSUPPORTED_FILE" | "FILE_TOO_LARGE" | undefined {
  if (!file.name.toLowerCase().endsWith(".docx")) return "UNSUPPORTED_FILE";
  if (file.size > MAX_TEMPLATE_BYTES) return "FILE_TOO_LARGE";
  return undefined;
}

const plural = (count: number, word: string) =>
  `${count} ${word}${count === 1 ? "" : "s"}`;

export function treeSummary(tree: ReviewTree): string {
  const fields = plural(tree.field_count, "field");
  if (tree.section_count === 0) return `We found ${fields}.`;
  return `We found ${fields} in ${plural(tree.section_count, "section")}.`;
}

/** Every section of the tree, nested ones included, in document order. */
function allSections(sections: ReviewSection[]): ReviewSection[] {
  return sections.flatMap((s) => [s, ...allSections(s.sections)]);
}

/** Every field of the tree, in document order: the loose ones, then each section's. */
function allFields(tree: ReviewTree): ReviewField[] {
  return [
    ...tree.fields,
    ...allSections(tree.sections).flatMap((s) => s.fields),
  ];
}

export function suggestedChoices(tree: ReviewTree): Choices {
  return {
    fields: Object.fromEntries(
      allFields(tree).map((f) => [f.key, f.when_missing]),
    ),
    sections: Object.fromEntries(
      allSections(tree.sections).map((s) => [s.key, s.when_empty]),
    ),
  };
}

/** The body for "confirm": only what differs from the suggestion. */
export function changesFrom(
  tree: ReviewTree,
  choices: Choices,
): {
  fields: Record<string, WhenMissing>;
  sections: Record<string, WhenEmpty>;
} {
  const fields: Record<string, WhenMissing> = {};
  for (const f of allFields(tree)) {
    if (choices.fields[f.key] !== f.when_missing)
      fields[f.key] = choices.fields[f.key];
  }
  const sections: Record<string, WhenEmpty> = {};
  for (const s of allSections(tree.sections)) {
    if (choices.sections[s.key] !== s.when_empty)
      sections[s.key] = choices.sections[s.key];
  }
  return { fields, sections };
}

/** The labels that disappear from a report when the CV has nothing for them. */
export function whatWillBeRemoved(
  tree: ReviewTree,
  choices: Choices,
): { fields: string[]; sections: string[] } {
  return {
    fields: allFields(tree)
      .filter((f) => choices.fields[f.key] === "remove_line")
      .map((f) => f.label),
    sections: allSections(tree.sections)
      .filter((s) => choices.sections[s.key] === "remove_section")
      .map((s) => s.label),
  };
}

/**
 * The last characters of an id, enough to tell two people apart in a table. The end, because
 * the local sign-in ids all start the same way.
 */
export const shortId = (id: string | null): string =>
  id === null ? "–" : id.slice(-8);

/** A date as YYYY-MM-DD in UTC, so every viewer sees the same day. */
export const dayOf = (iso: string | null): string =>
  iso === null ? "–" : iso.slice(0, 10);

const SOURCES: Record<string, string> = {
  cv: "From the CV",
  "position.job_title": "From the position: job title",
  "position.hiring_company": "From the position: hiring company",
  "system.report_date": "The date the report is made",
  "position.consultant_email": "The email of the consultant",
};

export function sourceText(source: string): string {
  return SOURCES[source] ?? "Filled in automatically";
}

const GENERIC_MESSAGE = "Something went wrong. Please try again.";

// Only the codes these pages can show. Anything else, including text typed into the address
// bar, gets the generic message, so a page never prints what it was handed.
const MESSAGES: Record<string, string> = {
  UNSUPPORTED_FILE: "Only Word files (.docx) can be uploaded as templates.",
  FILE_TOO_LARGE:
    "This file is larger than 5 MB. Please upload a smaller template.",
  REQUEST_TOO_LARGE:
    "This file is larger than 5 MB. Please upload a smaller template.",
  STORAGE_UNAVAILABLE: "The file could not be saved. Please try again.",
  TEMPLATE_REJECTED:
    "This template contains content we don't accept (for example macros or external links). Save it as a plain .docx and upload again.",
  TEMPLATE_NOT_UNDERSTOOD:
    "We couldn't identify where the data goes in this template. Check it and upload again.",
  TEMPLATE_TOO_LARGE:
    "This template is too long for us to read in one go. Try a shorter version.",
  AI_BUSY:
    "The AI service is busy right now. Please upload the template again in a few minutes.",
  AI_DAILY_LIMIT:
    "The daily AI limit has been reached. Please upload the template again tomorrow.",
  AI_UNAVAILABLE:
    "The AI service is unavailable. Please try again later; if it persists, contact support.",
  AI_REJECTED_CONTENT:
    "The AI service declined to process this template. Please check the file.",
  INVALID_STATE:
    "This template was already confirmed or cancelled. Reload the page.",
  NOT_FOUND: "We couldn't find that template. Go back and try again.",
  FORBIDDEN: "Your role doesn't allow this action.",
  UNAUTHENTICATED: "Your session has ended. Sign in again.",
};

export function templateMessage(code: string | null | undefined): string {
  return (code != null && MESSAGES[code]) || GENERIC_MESSAGE;
}
