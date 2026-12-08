# Error handling and resilience

## Token budget

The project was built against a small model quota, so every call is budgeted (`reports_core/llm/token_budget.py`): a rolling per-minute budget (`LLM_TPM_BUDGET`, which also sets the per-request limits), a conservative estimate before each call with room reserved for the answer, and the real usage afterwards. With Gemini the provider's token count is used for the instructions and inputs, and the local estimate is the fallback. A CV too long for one request loses pages from the end and the report is flagged as truncated.

## Retries

| Failure                        | Retried                                   | Then                                              |
| ------------------------------ | ----------------------------------------- | ------------------------------------------------- |
| 429                            | yes, `Retry-After` or backoff with jitter | `AI_BUSY`                                         |
| 5xx, connection error, timeout | yes, backoff                              | `AI_BUSY`                                         |
| Daily request quota used up    | no                                        | `AI_DAILY_LIMIT`                                  |
| Content filter                 | no                                        | `AI_REJECTED_CONTENT`                             |
| Bad credentials                | no                                        | `AI_UNAVAILABLE`                                  |
| Answer that fails validation   | once, with the errors                     | `EXTRACTION_INVALID` or `TEMPLATE_NOT_UNDERSTOOD` |

When the retries inside a job run out, the job is queued again later, up to 3 attempts.

The per-minute 429 stays `AI_BUSY` and waits for the delay the server gives. The per-day quota is not retried.

## Idempotent jobs

- A unique key allows one job per report.
- A claimed job holds a lease; if the worker dies, another claim picks it up.
- The report file has a deterministic path, so writing it twice is harmless.
- Status changes are compare-and-set, so a late duplicate cannot move a finished report back.
- A partial unique index allows one report in progress per candidate.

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
| `INVALID_STATE`           | "This template was already confirmed or cancelled. Reload the page."                                                                   |
| `RATE_LIMITED`            | "You're doing that too often. Please wait a few minutes and try again."                                                                |
| `UNAUTHENTICATED`         | "Your session has expired. Please sign in again."                                                                                      |
| `FORBIDDEN`               | "Your role doesn't allow this action."                                                                                                 |
| `NOT_FOUND`               | "We couldn't find that file. Go back and try again."                                                                                   |
| `INVALID_INPUT`           | "Check the form: a job title and a hiring company are needed, each up to 200 characters."                                              |
| `TOO_MANY_FILES`          | "Upload at most 10 files at a time."                                                                                                   |
| `REQUEST_TOO_LARGE`       | "This file is too large to upload."                                                                                                    |
| `STORAGE_UNAVAILABLE`     | "The file could not be saved. Please try again."                                                                                       |
| `INTERNAL`                | "Something went wrong on our side. Please try again; reference: {correlation_id}."                                                     |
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
| `OWN_ACCOUNT`             | "You can't block or unblock your own account."                                                                                         |

## Observability

The API and the worker write one JSON object per line with an allow-list of keys. A correlation id follows a request from the web app through the job to the worker, and appears in the error answer so a user can quote it.
