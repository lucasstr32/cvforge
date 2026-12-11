# Security and privacy

CVs are personal data and uploaded files are hostile until proven otherwise.

## Threats and controls

| Threat                 | Controls                                                                                           |
| ---------------------- | -------------------------------------------------------------------------------------------------- |
| Secret leakage         | Server-side secrets only, gitleaks locally and in CI, Key Vault, OIDC                              |
| Privilege escalation   | Role guard on every route, enforced by a test that enumerates routes                               |
| Personal data exposure | Private blobs, downloads streamed by the API, scrubbed logs                                        |
| Malicious uploads      | Strict validation, hardened XML parsing, sandboxed PDF process                                     |
| Prompt injection       | Content treated as data, structured outputs, no tools, schema validation                           |
| Brute force and abuse  | Sign-in, reset and invitation rate limits, upload size caps, token budget, hashed single-use links |

## Authentication and authorisation

- Email and password accounts with two roles, `Consultant` and `Manager`. No open sign-up: a one-time setup code creates the first Manager, who invites everyone else.
- Passwords are hashed with scrypt and a random salt. Common passwords and simple patterns are refused. An unknown email takes the same time and gets the same answer as a wrong password.
- Invitation and reset links carry their secret after the `#`, so it reaches no server log. Only its SHA-256 is stored, and a link works once.
- The API signs short-lived tokens, and loads the account on every request: a block, role change, deletion or password change takes effect immediately.
- Managers block, delete and change the role of other accounts, never their own. The active Manager rows are locked before any of these changes, so two Managers acting on each other at once cannot leave the system without one. A deleted account's positions pass to the Manager who deleted it.
- Hiding a button in the UI is cosmetic. The API decides.
- Deletions, template changes and report downloads are written to an audit log that the application can append to but not change. Entries hold ids only.

## Personal data

- Blob names are UUIDs, never file names, and nothing has a public URL.
- Logs carry ids and error codes only, through an allow-list and a scrubbing filter. A test runs a synthetic CV through the pipeline and checks that nothing from it is logged.
- Only the CV and the schema are sent to the model: no position, consultant or other candidate data.
- Deleting a candidate or position removes its rows and files. Database backups keep deleted data until they expire.
- In the Bicep templates, Postgres and Blob have public access off and are reached through private endpoints inside a virtual network (code only, not deployed yet). The only exception is an optional firewall rule for one admin IP, used for the one-off database bootstrap; redeploying without it turns public access off again.
- The repository holds invented people only.

## Upload validation

| Check          | CV (PDF)                            | Template (DOCX)                                      |
| -------------- | ----------------------------------- | ---------------------------------------------------- |
| Size           | at most 2 MB, 10 files              | at most 5 MB                                         |
| Type           | magic bytes, not extension          | zip with a Word main document                        |
| Active content | never executed                      | macros, ActiveX and OLE objects rejected             |
| External links | -                                   | rejected, hyperlinks excepted                        |
| Zip bombs      | -                                   | limits on entries, size and compression ratio        |
| XML            | -                                   | no entities, DTDs or network; any `DOCTYPE` rejected |
| Pages          | at most 7, encrypted files rejected | -                                                    |

## Templates drawn in the browser

The review page draws Word files with a JavaScript library, so a hostile template could try to reach the browser.

- Only files that passed the upload checks above are drawn, always as served by the API. A file is never drawn before it is uploaded.
- Those checks allow external hyperlinks, so before the drawing is put on the page every link loses its target, and scripts, frames, forms and embedded objects are removed. Embedded HTML parts are turned off in the library.
- The drawing sits in a shadow root, so its styles cannot restyle the app. The Content Security Policy is unchanged: it blocks requests to other sites.
- Previews hold invented sample values only, never CV data.

## PDF parsing in isolation

PDFs are read by pypdfium2 in a separate process with an empty environment, time, memory and CPU limits, no file writes, and an audit hook that blocks sockets and new processes. Only text and page images come back. A crash becomes a normal error and leaves the worker running. Container-level network isolation is a possible next step.

## Prompt injection

The instructions state that the document is data. Document content goes in delimited input parts, never into the instructions. The model has no tools, so an injected sentence can at most change a value, and every value is validated and inserted as plain text. A synthetic CV with injection text is part of the test suite.

## Web

`HttpOnly`, `SameSite=Lax` session cookies; HSTS, a Content Security Policy, `nosniff` and `frame-ancestors 'none'`. Rate limits cover sign-in, password reset and set, and invitations; uploads are bounded by file size, files per batch, page count and the AI token budget. Rate limits are held in memory per API replica; a shared store would be needed to scale out.
