# Error handling and resilience

## Token budget

The project was built against a small model quota, so every call is budgeted (`reports_core/llm/token_budget.py`): a rolling per-minute budget (`LLM_TPM_BUDGET`, which also sets the per-request limits), a conservative estimate before each call with room reserved for the answer, and the real usage afterwards. With Gemini the provider's token count is used for the instructions and inputs, and the local estimate is the fallback. A CV too long for one request loses pages from the end and the report is flagged as truncated.

## Retries

| Failure                        | Retried                                                        | Then                      |
| ------------------------------ | -------------------------------------------------------------- | ------------------------- |
| 429                            | yes, `Retry-After` or backoff with jitter                      | `AI_BUSY`                 |
| 5xx, connection error, timeout | yes, backoff                                                   | `AI_BUSY`                 |
| Daily request quota used up    | no                                                             | `AI_DAILY_LIMIT`          |
| Content filter                 | no                                                             | `AI_REJECTED_CONTENT`     |
| Bad credentials                | no                                                             | `AI_UNAVAILABLE`          |
| CV extraction fails validation | once, with the errors                                          | `EXTRACTION_INVALID`      |
| Template map fails validation  | up to 3 rounds of a fresh call and 2 repairs, at most 10 calls | `TEMPLATE_NOT_UNDERSTOOD` |

When the retries inside a job run out, the job is queued again later, up to 3 attempts. A storage or database error that may pass by itself (a lost connection, a timeout, a 429 or 5xx from Blob Storage) is retried the same way; if it never passes, the job ends as `INTERNAL`.

A template map repair sends back the invalid map and its errors when the request limit has room for it, otherwise the errors alone. A truncated or non-JSON answer ends its round and the next round starts fresh. The first valid map gets one review call; if the review fails in any way the valid map is kept. `TEMPLATE_ANALYSIS_MAX_CALLS` sets the call cap. A Manager can retry a failed analysis from the review page, which queues the same file again.

The per-minute 429 stays `AI_BUSY` and waits for the delay the server gives. The per-day quota is not retried.

## Idempotent jobs

- A unique key allows one job per report.
- A claimed job holds a 2-minute lease, renewed every 30 seconds while it runs. If the worker dies, another claim picks the job up after 2 minutes, as a new attempt.
- An attempt renews its lease for at most 15 minutes. So a job's running time is bounded (3 attempts plus their waits). Time spent waiting in the queue does not count.
- When a job is given up, the job and its report (or template version) are failed in one transaction. If one write fails, neither happens and the next claim tries again.
- On start, the worker fails any report or template version left in progress with no live job, for example after a crash.
- A database error outside a job (the claim itself) does not stop the worker: it waits, with a growing delay, and tries again.
- The report file has a deterministic path, so writing it twice is harmless.
- Status changes of reports and template versions are compare-and-set. A late duplicate cannot move a finished report back, and a template the Manager deleted while the model was working stays deleted.
- A partial unique index allows one report in progress per candidate.
- A user can stop a job (templates: Managers, reports: both roles). The job and its subject are failed together with the code `STOPPED`, and the lease is removed. Before each model call, retries included, the worker checks that it still holds the lease and ends the job quietly if not. The call in progress is not cut off, but its answer is dropped: the analysis save needs the lease, and a report's status moves only from a working status. If the work ends at the same moment, one of the two wins: the stop answers 409, or nothing is saved.
- On shutdown the worker has 10 minutes to finish the job it is running.

## Report status

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> reading_cv
  reading_cv --> extracting
  extracting --> rendering
  rendering --> ready
  reading_cv --> failed
  extracting --> failed
  rendering --> failed
  extracting --> queued: AI busy
```

## User-facing messages

The catalog is in `reports_app/errors.py`. Messages never contain document content, file names or stack traces.

| Code                      | Message shown                                                                                                                          |
| ------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| `UNSUPPORTED_FILE`        | "Only PDF files can be uploaded as CVs."                                                                                               |
| `FILE_TOO_LARGE`          | "This file is larger than 2 MB. Please upload a smaller PDF."                                                                          |
| `TOO_MANY_PAGES`          | "This PDF has more than 7 pages. Please upload the CV only."                                                                           |
| `PDF_ENCRYPTED`           | "This PDF is password-protected. Please upload an unprotected copy."                                                                   |
| `PDF_UNREADABLE`          | "We couldn't read this PDF. Try exporting it again from the original document."                                                        |
| `NOT_A_CV`                | "This document doesn't look like a CV. Check the file and upload it again."                                                            |
| `MULTIPLE_CANDIDATES`     | "This file seems to contain more than one CV. Please upload one CV per file."                                                          |
| `AI_BUSY`                 | "The AI service is busy right now. Your report wasn't generated — try 'Generate again' in a few minutes."                              |
| `AI_DAILY_LIMIT`          | "The daily AI limit has been reached. Try again tomorrow."                                                                             |
| `AI_UNAVAILABLE`          | "The AI service is unavailable. Please try again later; if it persists, contact support."                                              |
| `AI_REJECTED_CONTENT`     | "The AI service declined to process this document. Please check the file or prepare this report manually."                             |
| `EXTRACTION_INVALID`      | "We couldn't extract the data reliably from this CV. Try 'Generate again'."                                                            |
| `TEMPLATE_REJECTED`       | "This template contains content we don't accept (for example macros or external links). Save it as a plain .docx and upload again."    |
| `TEMPLATE_NOT_UNDERSTOOD` | "We couldn't identify where the data goes in this template. Check it and upload again."                                                |
| `TEMPLATE_TOO_LARGE`      | "This template is too long for us to read in one go. Try a shorter version."                                                           |
| `NO_TEMPLATE`             | "No template in use — ask a Manager."                                                                                                  |
| `INVALID_STATE`           | "This template is in use or has changed. Reload the page."                                                                             |
| `RATE_LIMITED`            | "You're doing that too often. Please wait a few minutes and try again."                                                                |
| `UNAUTHENTICATED`         | "Your session has expired. Please sign in again."                                                                                      |
| `FORBIDDEN`               | "Your role doesn't allow this action."                                                                                                 |
| `NOT_FOUND`               | "We couldn't find that file. Go back and try again."                                                                                   |
| `INVALID_INPUT`           | "Check the form: a job title and a hiring company are needed, each up to 200 characters."                                              |
| `TOO_MANY_FILES`          | "Upload at most 10 files at a time."                                                                                                   |
| `REQUEST_TOO_LARGE`       | "This upload is too large. Upload at most 10 PDFs of up to 2 MB each."                                                                 |
| `STORAGE_UNAVAILABLE`     | "The file could not be saved. Please try again."                                                                                       |
| `INTERNAL`                | "Something went wrong on our side. Please try again; reference: {correlation_id}."                                                     |
| `STOPPED`                 | "This was stopped before it finished. You can start it again."                                                                         |
| `INVALID_EMAIL`           | "Enter a valid email address."                                                                                                         |
| `INVALID_CREDENTIALS`     | "The email or password is not correct."                                                                                                |
| `ACCOUNT_BLOCKED`         | "This account is blocked. Ask a Manager to unblock it."                                                                                |
| `ACCOUNT_EXISTS`          | "An account with this email address already exists."                                                                                   |
| `INVALID_LINK`            | "This link no longer works. Ask for a new one."                                                                                        |
| `WEAK_PASSWORD`           | "Choose a password of 8 to 128 characters. It must not be your email address, a common password or a simple pattern such as 12345678." |
| `EMAIL_NOT_SENT`          | "The email could not be sent. Please try again later."                                                                                 |
| `SETUP_CLOSED`            | "Setup is already done. Sign in, or ask a Manager for an invitation."                                                                  |
| `SETUP_CODE_INVALID`      | "The setup code is not correct."                                                                                                       |
| `ACCOUNT_NOT_FOUND`       | "We couldn't find that account. Reload the page."                                                                                      |
| `OWN_ACCOUNT`             | "You can't change or delete your own account."                                                                                         |
| `LAST_MANAGER`            | "There must always be one active Manager. Make someone else a Manager first."                                                          |

## Observability

The API and the worker write one JSON object per line with an allow-list of keys. A correlation id follows a request from the web app through the job to the worker, and appears in the error answer so a user can quote it.
