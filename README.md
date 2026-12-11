# CVForge

**Turn a stack of CVs into client-ready Word reports, using your own template, without letting the AI touch your design.**

[![CI](https://github.com/lucasstr32/cvforge/actions/workflows/ci.yml/badge.svg)](https://github.com/lucasstr32/cvforge/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-blue)
![TypeScript](https://img.shields.io/badge/TypeScript-strict-blue)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)

A full-stack AI document automation platform for recruitment teams. A Manager uploads any `.docx` report template; the system works out where the data goes. Consultants upload PDF CVs and download finished reports that look exactly like the template. A CV in another language comes out in English, with names kept as written.

## What makes it interesting

| Problem                                              | Solution                                                                                                  | Code                                                             |
| ---------------------------------------------------- | --------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| Templates change and nobody wants a developer for it | The model classifies the template into a map, code validates it, a human confirms it                      | [template/](apps/api/src/reports_core/template)                  |
| AI output can wreck formatting                       | The model only returns data. The renderer clones the template's XML and tests prove the rest is identical | [rendering/](apps/api/src/reports_core/rendering)                |
| LLM tests are slow, costly and flaky                 | One gateway with record and replay: the whole suite runs offline with no API key                          | [llm/](apps/api/src/reports_core/llm)                            |
| Model quotas are small                               | Token estimation, a rolling per-minute budget, and retries that respect `Retry-After`                     | [token_budget.py](apps/api/src/reports_core/llm/token_budget.py) |
| Uploaded files are hostile                           | Zip bomb, macro and XXE checks; PDFs parsed in a locked-down child process                                | [docx_safety.py](apps/api/src/reports_core/docx_safety.py)       |
| Long AI jobs must survive crashes                    | A Postgres job queue with leases, idempotency keys and compare-and-set status changes                     | [jobs/](apps/api/src/reports_app/jobs)                           |
| CVs are personal data                                | Role guard on every route, append-only audit log, logs that are tested never to leak                      | [docs/security.md](docs/security.md)                             |

## How it works

```mermaid
graph LR
  T[Word template] --> O[Outline] --> C[AI classifies blocks] --> V[Validate] --> R[Manager confirms]
  R --> S[Extraction schema]
  CV[PDF CV] --> P[Sandboxed read] --> E[AI extracts to schema]
  S --> E
  E --> D[Deterministic render] --> OUT[Word report]
```

**Stack:** Next.js and TypeScript · FastAPI and Python 3.12 · PostgreSQL · Blob Storage · Azure OpenAI · Docker · Bicep on Azure Container Apps · GitHub Actions with OIDC.

## Try it in one minute, no API key

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/). Recorded model answers for the synthetic files are included.

```bash
git clone https://github.com/lucasstr32/cvforge.git
cd cvforge/apps/api
uv sync
LLM_CASSETTE_DIR=../../fixtures/synthetic/cassettes uv run python -m reports_core generate \
  --template ../../fixtures/synthetic/templates/base.docx \
  --cv ../../fixtures/synthetic/cvs/multi-position.pdf \
  --position-title "Senior Data Engineer" --client "Northwind Inc" \
  --out report.docx
```

Open `report.docx`.

## Run the whole app

Needs Docker with Compose v2, Node 22, Python 3.12+ and `uv`.

1. `npm ci && (cd apps/api && uv sync)`
2. Copy `.env.tpl` to `.env` and fill it in. Use random values of 32+ characters for passwords and secrets. Database URLs carry no password:

   | When                | Variables                                                                                                                                                        |
   | ------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
   | Always              | `DB_ADMIN_PASSWORD`, `DB_PASSWORD`, `DB_MIGRATIONS_PASSWORD`, `AUTH_SECRET`, `AUTH_TOKEN_SECRET`, `AUTH_BOOTSTRAP_CODE`                                          |
   | Always              | `DATABASE_URL=postgresql+psycopg://reports_app@127.0.0.1:5432/reports`<br>`DATABASE_MIGRATIONS_URL=postgresql+psycopg://reports_migrator@127.0.0.1:5432/reports` |
   | Real model (Azure)  | `LLM_MODE=live`, `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_KEY`                                                                      |
   | Real model (Gemini) | `LLM_PROVIDER=gemini`, `LLM_MODE=live`, `GEMINI_MODEL` (for example `gemini-3.5-flash-lite`; Gemini 3 or later only), `GEMINI_API_KEY` (from Google AI Studio)   |

   Keep `LLM_TPM_BUDGET` under the model's tokens-per-minute limit. `LLM_MAX_OUTPUT_TOKENS` is optional and overrides the output limit of each call; Gemini needs more output tokens than the Azure defaults allow for a template map, so set it to about `8192` with Gemini. `GEMINI_REVIEW_MODEL` (optional) names a second model that reviews each template map; `TEMPLATE_ANALYSIS_MAX_CALLS` (default 10) caps the calls of one analysis.

3. `scripts/run-local.sh`, then open <http://localhost:3000/setup> with your setup code. Emails are written to a local folder printed at startup.
4. Upload `fixtures/synthetic/templates/base.docx`, check the sample report drawn in the page, confirm it, create a position and upload a CV from `fixtures/synthetic/cvs/`.

## Quality

- **1,700+ automated tests** across the core library, API and web app, including byte-level document fidelity checks.
- Lint, strict type checks, architecture boundary checks, image builds and secret scanning in CI.
- Integration tests and a migration round trip against a real Postgres in CI.

```bash
npm run lint && npm run typecheck && npm run test:unit
```

## Documentation

[Architecture](docs/architecture.md) · [Security and privacy](docs/security.md) · [Testing](docs/testing.md) · [Error handling](docs/error-handling.md) · [Deployment](docs/deployment.md)

## Known limits and next steps

- Template analysis is not deterministic: a hard template can still fail after every repair round; the Manager can retry it from the review page.
- In the templates, Postgres and Blob are reachable only through private endpoints. The templates compile in CI but have not been deployed. Key Vault and the container registry still use public endpoints.
- One worker and an in-memory token budget: scaling out needs a shared limiter.
- On the Gemini free tier the per-day request cap ends in `AI_DAILY_LIMIT`; it is not retried.
- Inputs are trimmed with a local token estimate while the budget uses the provider's count, so a request can rarely still be refused as too large.
- The Gemini provider and template analysis settings in the Bicep files have not been deployed, and neither has the private network.

## About

Born from a technical challenge, anonymised and developed further as a portfolio project. All names, templates and CVs in this repository are invented.

## Licence

[MIT](LICENSE)
