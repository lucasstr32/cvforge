# Architecture

## Principles

1. **The template is data.** A Word template is analysed once, at upload, into a _template map_. A Manager reviews and confirms it, and it is then frozen. Report generation is deterministic from the frozen map.
2. **The model never touches the design.** It only classifies template blocks and extracts CV values. All XML is produced by the renderer, which clones the template's own elements.
3. **The core is a library.** Analysis, extraction and rendering live in `reports_core`, with no web, database or cloud code. CI enforces this with an import-linter contract.
4. **Boring and explainable.** One database (which also holds the job queue), one blob store, one worker, a thin UI.

## Components

```mermaid
graph TB
  B[Browser] -->|session cookie| W[web: Next.js]
  W -->|user's bearer token| A[api: FastAPI]
  A --> DB[(PostgreSQL<br/>data + job queue)]
  A --> BS[(Blob storage)]
  WK[worker: Python] --> DB
  WK --> BS
  WK -->|structured outputs| M[Language model]
  A -->|invitations and resets| MAIL[SMTP]
```

| Component      | Does                                                                 | Never                                        |
| -------------- | -------------------------------------------------------------------- | -------------------------------------------- |
| `web`          | Pages, sign-in, server-side calls to the API                         | Decides authorisation or holds the model key |
| `api`          | Accounts, role guard on every route, use cases, downloads, audit     | Calls the model or parses documents inline   |
| `worker`       | Claims jobs, reads PDFs in a sandbox, calls the model, renders       | Serves HTTP                                  |
| `reports_core` | Template outline, map and schema; extraction; rendering; LLM gateway | Imports from `reports_app`                   |

**Why a Postgres queue?** A report and its job are created in one transaction, there is no extra service to run, and the queue is easy to inspect. Jobs are claimed with `FOR UPDATE SKIP LOCKED` and a lease.

## Data model

`template_versions`, `positions`, `candidates`, `cv_documents`, `reports`, `jobs`, `users`, `account_tokens` and an append-only `audit_events`. Each report records which template version and which CV it was built from. Deleting a position cascades to its candidates, CVs and reports, and removes their files.

## Template to schema

1. **Outline (deterministic).** The `.docx` is opened with a hardened parser, runs split by Word are merged, and every paragraph becomes a block with an id, its run texts and layout hints. The outline is sent as compact text.
2. **Classification (model).** One structured-output call returns a flat map: a role for each block, a list of fields and a list of repeating groups.

   | Role                | Rendering                                         |
   | ------------------- | ------------------------------------------------- |
   | `static`            | Kept byte-identical                               |
   | `line`              | Slots filled with field values                    |
   | `instruction`       | Removed; its text becomes guidance for extraction |
   | `consultant_prompt` | Kept for the consultant to write                  |
   | `sample`            | Extra example rows, removed                       |

3. **Validation (deterministic).** The map is checked against the real document. For example, the dates on a position line must be the position's own, not the company's. Code first repairs what it can decide alone: example text left behind a tab is replaced by the value, and the extra example rows of a list are dropped, so neither reaches a report. On errors the model gets the error list and one more try.

The extraction schema is then derived from the map, so **a new label in a template becomes a new extracted field with no code change**.

Extraction writes every value in English: a CV in another language is translated in the same call, while the names of people, companies, institutions and places stay as written.

## Report rendering

Clone-and-fill on the XML was chosen over a tag-based templating library: untouched elements stay byte-identical, which is easy to prove, and the template needs no special markup.

### Values

A CV field comes from its group's item; other fields (job title, hiring company, report date, consultant email) come from the application. A missing or empty value counts as "not in CV".

### Remove the line or keep it blank

| Extraction status | Policy             | Result           |
| ----------------- | ------------------ | ---------------- |
| `found`           | any                | Fill the value   |
| `not_applicable`  | any                | Remove the line  |
| `not_in_cv`       | `remove_line`      | Remove the line  |
| `not_in_cv`       | `keep_label_blank` | Keep, left empty |

A line with several slots is removed only when none is filled and at least one says remove.

### Formatting

- Dates follow the template's mask: `XXXX` gives `2019` or `2019–2023`; `XXXX-XX` gives `2019-03`. An ongoing role ends in the English word "present": `2019–present`, or `2019-03 - present` when the mask has two tokens (the template's own separator is kept). With two tokens and no end date, only the start is written, with no separator left over.
- A text value is a list of lines, one per point. Bullet characters at the start of a line (`•`, `-`, `*`) are removed when whitespace follows, so `-5 degrees` and `co-founder` stay. XML-invalid characters are stripped.
- When a value cannot be split into paragraphs (see below), its lines are joined into one line: with a space after `.`, `;`, `:`, `!` or `?`, and with `, ` otherwise.
- A value is capped at 2,000 characters. A longer one is cut after a whole word and ends in `…`, so the cut is visible.

### Filling one paragraph

Each slot is a range inside one run. Ranges are replaced right to left and the run keeps its formatting. Spaces or a tab at the edges of the replaced text stay, so a value is never glued to the one next to it. Two values whose replaced texts touch, with nothing between them, get one space between them (a language and its level read "Tamil Native", not "TamilNative"). Text is set through lxml, so CV content can never become markup. A removed line drops its paragraph, except where Word needs it (a section break or a table cell's last paragraph).

A text with several lines becomes one paragraph per line, when it is the last slot of the paragraph, nothing but spaces follows it (any later run counts, also a field), and the paragraph has no section break. The first line goes in the template's paragraph. Each extra paragraph is new: a copy of the paragraph's properties (style, bullet or number, indent, spacing) and one run with the formatting of the slot's run. The run starts with the tabs that stand before the slot, so a label is not repeated and the points line up. Bookmarks, drawings and section breaks are never copied, and an element bookmark goes only on the first paragraph. In any other case the lines are joined into one.

### Groups

Each item is cloned from the group's default layout, then child groups recurse. An item uses the `single_child` layout (one line for the company and its position) instead when it has exactly one child item and nothing found would be lost: every text of the item and of its child has a slot in that layout, the child has no list with items of its own, and a date that the layout does not show equals one that it shows. The line is filled with the values of the item and of its child together. Without that layout in the template, or when something would be lost, the default layout is used. Items sort newest first by default. An empty group is removed or keeps its heading with one blank row, as its policy says.

### Whole document

Only the body, headers and footers are rewritten. Every other part of the file is copied byte for byte.

### Sample values

A Manager previews a template with obviously fake values generated from its schema. Every group gets two items, and the two positions of a company share out its time, so no date range is repeated.

### Preview

The review page draws the sample report in the browser, next to the list of fields and sections. For each one the Manager chooses what happens when a CV has no value for it, and sees the effect at once.

- `POST /templates/{id}/preview.docx` renders the sample with the unsaved choices and, optionally, without a value for one element. It uses the real renderer, so the preview follows the same rules as a report. It saves nothing.
- In a preview, and only there, the renderer adds an invisible bookmark named `el.<key>.<n>` at each value and section heading. The page uses them to highlight an element, and to know which one was clicked. A report never has them: a test pins the bytes of the default render.
- The browser draws the Word file with `docx-preview`. This avoids running an office suite on the server, and gives HTML that can be highlighted. It is a close approximation of Word, not an exact one, so the file can still be downloaded.

## Template versions

`analyzing → pending_review → confirmed`, or `failed` / `cancelled`. One confirmed version is active. A report made with another version is shown as outdated and can be generated again, alone or with every other outdated report of its position.

The worker analyses a template, so a Manager can leave the page meanwhile: the Templates page lists every unfinished template with its state.

A Manager can stop an analysis. The version becomes `failed` with the code `STOPPED` and can be started again with the same file, which queues a new job. The same goes for a report in progress, which either role can stop. Stopping ends the job and the version (or report) in one transaction. The model call in progress cannot be cut off, so the worker drops its answer and makes no further call. A stopped job saves nothing, so an old run can never finish a version that was started again.

A version has an optional name (up to 80 characters) and description (up to 200), which a Manager can change in any status except deleted. A new upload is named after its file, without the `.docx`. Older versions have none and are shown by their number. The text is cleaned (trimmed, inner spaces and line breaks made one space) and never written to logs or the audit trail.

Any version that is not in use can be deleted, finished or not. Its file and what was read from it go. The row stays as `cancelled`, because reports point to it and its number must not be used again, so finished reports can still be downloaded. One conditional update does it, so a version put in use at the same moment is never deleted.

## Code layout

```
apps/web/                  Next.js (App Router, strict TypeScript)
apps/api/src/reports_core/ template/ extraction/ rendering/ llm/
apps/api/src/reports_app/  api/ services/ persistence/ jobs/ storage/ auth/ observability/
fixtures/synthetic/        invented templates, CVs and recorded model answers
infra/                     Bicep
```

The model is reached through one gateway protocol with two single-call clients, Azure OpenAI and Gemini, chosen by `LLM_PROVIDER`. The resilient gateway applies the token budget and the retries for both, and with Gemini the budget uses the provider's token count.

Route handlers hold no business logic: they apply the role guard, call one service and map the result. Services receive their dependencies through constructors, so tests swap in fakes.
