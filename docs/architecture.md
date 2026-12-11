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

- Dates follow the template's mask: `XXXX` gives `2019` or `2019–2023`; `XXXX-XX` gives `2019-03`. An ongoing role is an open range.
- Every value is one line: newlines become `, `. XML-invalid characters are stripped and length is capped.

### Filling one paragraph

Each slot is a range inside one run. Ranges are replaced right to left and the run keeps its formatting. Spaces or a tab at the edges of the replaced text stay, so a value is never glued to the one next to it. Text is set through lxml, so CV content can never become markup. A removed line drops its paragraph, except where Word needs it (a section break or a table cell's last paragraph).

### Groups

Each item is cloned from the group's default layout, then child groups recurse. Items sort newest first by default. An empty group is removed or keeps its heading with one blank row, as its policy says.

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
