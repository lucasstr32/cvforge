# Deployment on Azure

The infrastructure is defined in `infra/` (Bicep) and released by `.github/workflows/deploy.yml`. There is no public demo running.

## Resources

| Resource                        | Why                                                                    |
| ------------------------------- | ---------------------------------------------------------------------- |
| Container Apps                  | Public web app, internal API, worker and a migrations job, in the VNet |
| PostgreSQL Flexible Server      | Data and job queue; Entra sign-in only, no password, private endpoint  |
| Blob Storage                    | Templates, CVs and reports; shared keys off, private endpoint only     |
| Virtual network and private DNS | Private endpoints for Postgres and Blob                                |
| Key Vault                       | Model key, signing secrets, setup code, SMTP password                  |
| Container Registry              | Images tagged by git commit                                            |
| Log Analytics                   | JSON logs from the containers                                          |

## Network

`infra/modules/network.bicep` creates a virtual network with two subnets: `apps` (10.0.0.0/23, delegated to the Container Apps environment) and `endpoints` (10.0.2.0/24, private endpoints). Two private DNS zones, the Postgres privatelink zone and the blob privatelink zone, are linked to it.

- **Private:** Postgres and Blob have public network access disabled (Blob also denies by default in its network rules). Each has a private endpoint with a DNS zone group, from `infra/modules/private-endpoint.bicep`. The services keep their normal hostnames, which resolve to private IPs inside the VNet, so TLS `verify-full` still works.
- **Public:** the web app ingress, because users reach it from the internet. The API stays internal to the environment. Outbound calls to the model provider go to the internet.
- **Key Vault and the registry** still use public endpoints, protected by Entra and RBAC. Private endpoints for the registry need the Premium tier. This is a known limit.
- **Access from the apps:** the API, the worker and the migrations job reach Postgres and Blob through the private endpoints.
- **Admin access:** the optional `adminIpAddress` parameter of `infra/main.bicep` (empty by default) enables Postgres public access with one firewall rule, `AdminBootstrap`, for that IP only. It exists for the one-off bootstrap. Larger setups would run admin tasks from inside the VNet (Azure Bastion with a jump host, or a self-hosted CI runner in the VNet); the IP rule is the trade-off chosen for a small project.

## Identities

Each app and the migrations job has its own managed identity, with Key Vault access granted per secret. The internet-facing web app cannot read the model key, the CVs or the database. Only the migrations job can change the schema.

## First deployment

1. Create a resource group and deploy `infra/main.bicep` with `deployApps=false` and `adminIpAddress=<your public IP>` (`what-if` first).
2. Store the secrets in Key Vault: `auth-secret`, `api-token-secret`, `setup-code`, `smtp-password`, `model-api-key`.
3. Set yourself as the database's Entra admin and run `infra/postgres/bootstrap.sql` once. This works only because of the `AdminBootstrap` firewall rule from step 1.
4. Deploy again with `deployApps=true` and without `adminIpAddress`, which turns Postgres public access off. Pass the model and email settings as parameters. The model parameters are `modelProvider` (`azure` by default, or `gemini`), `geminiModel` and `llmTpmBudget`. The vault secret is still named `model-api-key`; the worker receives it as `GEMINI_API_KEY` or `AZURE_OPENAI_API_KEY` depending on the provider.
5. In GitHub, set the repository variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `AZURE_RESOURCE_GROUP` and `AZURE_NAME_PREFIX`, then run the Deploy workflow.
6. Open `/setup` with the setup code to create the first Manager.

The templates are compiled in CI (`az bicep build`), but the Gemini settings and the private network have never been deployed or run with `what-if`.

## Moving an existing deployment

A Container Apps environment cannot join a VNet in place. Delete the apps, the migrations job and the environment, then deploy with `deployApps=true`. Expect downtime. The web URL changes because the environment's default domain changes; the apps derive it automatically.

Postgres and Storage stay, and their private endpoints are added. In incremental mode Azure does not delete firewall rules that left the template (the old "all Azure services" rule, and `AdminBootstrap`). They do nothing while public access is off, and can be deleted by hand.

## Releases and rollback

The workflow signs in to Azure with OIDC (no stored credential), builds and pushes the images, runs the migrations, updates the apps and smoke-tests them. Rolling back means running it with an earlier commit SHA, which skips build and migrations. Migrations are additive, so the previous version keeps working. The one exception, the migration that lets Managers delete accounts, drops a foreign key that the previous version does not rely on.
