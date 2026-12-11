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

/** One template of the list: a confirmed version, or one that is not finished. */
export type TemplateVersion = {
  id: string;
  number: number | null;
  status: string;
  note: string | null;
  /** An email, or null when the account no longer exists. */
  uploaded_by: string | null;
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

/** Values that every report has, so there is nothing to choose for them. */
const ALWAYS_FILLED = new Set([
  "position.job_title",
  "position.hiring_company",
  "system.report_date",
]);

export const isAlwaysFilled = (field: ReviewField): boolean =>
  ALWAYS_FILLED.has(field.source);

/** The fields that never need a choice, from anywhere in the tree. */
export const alwaysFilled = (tree: ReviewTree): ReviewField[] =>
  allFields(tree).filter(isAlwaysFilled);

/** How many choices differ from the suggestion. */
export function changeCount(tree: ReviewTree, choices: Choices): number {
  const { fields, sections } = changesFrom(tree, choices);
  return Object.keys(fields).length + Object.keys(sections).length;
}

export type Selected = {
  key: string;
  label: string;
  /** What happens when a CV has no value for it; null when it always has one. */
  outcome: "hidden" | "blank" | null;
  kind: "field" | "section";
};

/** What is known about one element, by its key: a click in the document gives only that. */
export function elementOf(
  tree: ReviewTree,
  choices: Choices,
  key: string | null,
): Selected | null {
  const section = allSections(tree.sections).find((s) => s.key === key);
  if (section) {
    const hidden = choices.sections[section.key] === "remove_section";
    const outcome = hidden ? "hidden" : "blank";
    return { key: section.key, label: section.label, outcome, kind: "section" };
  }
  const field = allFields(tree).find((f) => f.key === key);
  if (!field) return null;
  const hidden = choices.fields[field.key] === "remove_line";
  const outcome = isAlwaysFilled(field) ? null : hidden ? "hidden" : "blank";
  return { key: field.key, label: field.label, outcome, kind: "field" };
}

/** Who did something: their email, as accounts have no name. */
export const personOf = (email: string | null): string =>
  email ?? "a deleted account";

/** A date and time in UTC, to tell apart two uploads of the same day. */
export const minuteOf = (iso: string | null): string =>
  iso === null ? "–" : `${iso.slice(0, 10)} ${iso.slice(11, 16)} UTC`;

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
  INVALID_STATE: "This template is in use or has changed. Reload the page.",
  NOT_FOUND: "We couldn't find that template. Go back and try again.",
  FORBIDDEN: "Your role doesn't allow this action.",
  UNAUTHENTICATED: "Your session has ended. Sign in again.",
};

export function templateMessage(code: string | null | undefined): string {
  return (code != null && MESSAGES[code]) || GENERIC_MESSAGE;
}
