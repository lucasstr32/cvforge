# Testing

## Levels

| Level       | Scope                                                       | Command                                |
| ----------- | ----------------------------------------------------------- | -------------------------------------- |
| Unit        | Core library, services, API routes, web components          | `npm run test:unit`                    |
| Fidelity    | Rendered documents against their templates                  | part of `cd apps/api && uv run pytest` |
| Integration | Repositories, constraints, queue and migrations on Postgres | `uv run pytest -m integration`         |
| End to end  | Browser flows on the local stack, replayed model            | `scripts/run-local.sh e2e`             |
| Live        | Real model calls on synthetic data                          | `npm run test:live`                    |

Integration tests need a database whose name ends in `_test`; they refuse anything else. CI runs them against a throwaway Postgres 16, after migrating up, down to base and up again; there a missing database fails the job instead of skipping the tests. CI also runs lint, types, unit tests, image builds and a secret scan.

## Record and replay

The model is reached through one gateway interface with three implementations: a real client, a recording wrapper and a replay client. A recorded answer (a _cassette_) is keyed by a hash of the instructions, inputs and schema.

- Tests and CI replay by default, so they are deterministic, free and need no API key.
- A missing cassette fails loudly. A changed prompt changes the key, so it must be recorded again.
- Cassettes are made from synthetic inputs only and hold no keys or headers.
- The replay client can inject rate limits, server errors, timeouts and refusals to test failure handling.

## Synthetic fixtures

Invented templates and CVs in `fixtures/synthetic/`, built by the `make_*.py` scripts next to them:

- templates with a new field, reordered sections, example values, writer instructions, placeholders split across runs and unsupported elements;
- CVs that are scanned, encrypted, corrupt, not a CV, missing data or carrying prompt injection;
- unsafe documents that must be rejected: macros, XXE, zip bomb, external relationships.

## Docx fidelity check

The core promise is that nothing outside the filled fields changes. `tests/fidelity/` canonicalises the template and the report, masks the blocks the map says will change, and requires the rest to be byte-identical, along with styles, numbering, theme, settings and section properties. Filled runs must keep their formatting.

## Other suites worth a look

- **Authorisation:** every route without a token and with each role; a new route without a guard fails the build.
- **Missing data:** every combination of status and policy.
- **Log leaks:** no name, email or phone from a CV reaches a log line.
- **Error catalog:** the table in [error-handling.md](error-handling.md) matches the code.
