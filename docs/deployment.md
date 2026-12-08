# Deployment on Azure

The infrastructure is defined in `infra/` (Bicep) and released by `.github/workflows/deploy.yml`. There is no public demo running.

## Resources

| Resource                   | Why                                                                |
| -------------------------- | ------------------------------------------------------------------ |
| Container Apps             | Public web app, internal API, worker and a migrations job          |
| PostgreSQL Flexible Server | Data and job queue; Entra sign-in only, no database password       |
| Blob Storage               | Templates, CVs and reports; shared keys and public access disabled |
| Key Vault                  | Model key, signing secrets, setup code, SMTP password              |
| Container Registry         | Images tagged by git commit                                        |
| Log Analytics              | JSON logs from the containers                                      |

Postgres and Storage currently use public endpoints protected by Entra authentication, TLS and firewall rules. Private networking is the next hardening step.

## Identities

Each app and the migrations job has its own managed identity, with Key Vault access granted per secret. The internet-facing web app cannot read the model key, the CVs or the database. Only the migrations job can change the schema.

## First deployment

1. Create a resource group and deploy `infra/main.bicep` with `deployApps=false` (`what-if` first).
2. Store the secrets in Key Vault: `auth-secret`, `api-token-secret`, `setup-code`, `smtp-password`, `model-api-key`.
3. Set yourself as the database's Entra admin and run `infra/postgres/bootstrap.sql` once.
4. Deploy again with `deployApps=true`, passing the model and email settings as parameters. The model parameters are `modelProvider` (`azure` by default, or `gemini`), `geminiModel` and `llmTpmBudget`. The vault secret is still named `model-api-key`; the worker receives it as `GEMINI_API_KEY` or `AZURE_OPENAI_API_KEY` depending on the provider.
5. In GitHub, set the repository variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP` and `AZURE_NAME_PREFIX`, then run the Deploy workflow.
6. Open `/setup` with the setup code to create the first Manager.

The `modelProvider`, `geminiModel` and `llmTpmBudget` parameters are code only: the Bicep was not compiled and the Gemini setup was not deployed.

## Releases and rollback

The workflow signs in to Azure with OIDC (no stored credential), builds and pushes the images, runs the migrations, updates the apps and smoke-tests them. Rolling back means running it with an earlier commit SHA, which skips build and migrations. Migrations are additive, so the previous version keeps working. The one exception, the migration that lets Managers delete accounts, drops a foreign key that the previous version does not rely on.
