// CVForge: the whole Azure estate, in one resource group (docs/deployment.md).
// Deployed in two passes: deployApps=false first, then deployApps=true.

targetScope = 'resourceGroup'

@description('Region. EU data residency.')
param location string = 'francecentral'

@description('Short lowercase letters and digits. Starts every resource name.')
@minLength(3)
@maxLength(12)
param namePrefix string

@description('Object ID of the developer. Becomes Key Vault Secrets Officer.')
param adminPrincipalId string

@description('GitHub repository as the sign-in token names it: owner@ownerId/name@repoId. Only workflows on its main branch may deploy. Get it with gh api repos/<owner>/<name>.')
param githubRepo string

@description('false creates everything except the apps; true adds the apps and the migrations job.')
param deployApps bool = false

@description('Full web image reference. Empty means the public placeholder image.')
param webImage string = ''

@description('Full api image reference. Empty means the public placeholder image.')
param apiImage string = ''

@description('Azure OpenAI endpoint the worker calls. Pass it on the command line, like the images.')
param modelEndpoint string = ''

@description('Azure OpenAI deployment name the worker calls.')
param modelDeployment string = ''

@description('Model provider the worker uses. The model-api-key vault secret holds that provider key.')
@allowed(['azure', 'gemini'])
param modelProvider string = 'azure'

@description('Gemini model name, used when modelProvider is gemini.')
param geminiModel string = ''

@description('Optional second Gemini model that reviews the template analysis. Empty: no review.')
param geminiReviewModel string = ''

@description('Most model calls one template analysis may use, repairs and review included.')
param templateAnalysisMaxCalls int = 10

@description('Tokens per minute the worker may use. Keep it under the model limit.')
param llmTpmBudget int = 8000

@description('Sender address of the invitation and reset emails. Pass it like the images.')
param emailFrom string = ''

@description('SMTP server and username of the email sender. The password is the smtp-password vault secret.')
param smtpHost string = ''
param smtpPort string = '587'
param smtpUsername string = ''

@description('Your public IP, only for the one-off database bootstrap. Leave empty afterwards: the database then has no public access.')
param adminIpAddress string = ''

var suffix = uniqueString(resourceGroup().id)
var registryName = '${namePrefix}acr${suffix}'
var vaultName = '${namePrefix}-kv-${take(suffix, 6)}'
var storageName = '${namePrefix}st${take(suffix, 8)}'
var serverName = '${namePrefix}-pg-${suffix}'
var databaseName = 'reports'

module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  params: { location: location, workspaceName: '${namePrefix}-logs' }
}

module identity 'modules/identity.bicep' = {
  name: 'identity'
  params: { location: location, namePrefix: namePrefix, githubRepo: githubRepo }
}

module network 'modules/network.bicep' = {
  name: 'network'
  params: { location: location, namePrefix: namePrefix }
}

module registry 'modules/registry.bicep' = {
  name: 'registry'
  params: {
    location: location
    registryName: registryName
    pullPrincipalIds: [
      identity.outputs.web.principalId
      identity.outputs.api.principalId
      identity.outputs.migrator.principalId
      identity.outputs.worker.principalId
    ]
    pushPrincipalId: identity.outputs.deploy.principalId
  }
}

module keyvault 'modules/keyvault.bicep' = {
  name: 'keyvault'
  params: { location: location, vaultName: vaultName, adminPrincipalId: adminPrincipalId }
}

// The per-secret grants need the secrets to exist, so they wait for pass two (the secrets are
// set by hand between the passes).
module keyvaultAccess 'modules/keyvault-access.bicep' = if (deployApps) {
  name: 'keyvault-access'
  params: {
    vaultName: keyvault.outputs.vaultName
    grants: [
      { secretName: 'auth-secret', principalId: identity.outputs.web.principalId }
      { secretName: 'api-token-secret', principalId: identity.outputs.api.principalId }
      { secretName: 'setup-code', principalId: identity.outputs.api.principalId }
      { secretName: 'smtp-password', principalId: identity.outputs.api.principalId }
      { secretName: 'model-api-key', principalId: identity.outputs.worker.principalId }
    ]
  }
}

module storage 'modules/storage.bicep' = {
  name: 'storage'
  params: {
    location: location
    storageName: storageName
    // The worker reads the CVs and writes the reports.
    blobContributorPrincipalIds: [identity.outputs.api.principalId, identity.outputs.worker.principalId]
    endpointSubnetId: network.outputs.endpointsSubnetId
    dnsZoneId: network.outputs.blobDnsZoneId
  }
}

module postgres 'modules/postgres.bicep' = {
  name: 'postgres'
  params: {
    location: location
    serverName: serverName
    databaseName: databaseName
    endpointSubnetId: network.outputs.endpointsSubnetId
    dnsZoneId: network.outputs.postgresDnsZoneId
    adminIpAddress: adminIpAddress
  }
}

module apps 'modules/containerapps.bicep' = if (deployApps) {
  name: 'apps'
  dependsOn: [keyvaultAccess]
  params: {
    location: location
    namePrefix: namePrefix
    infrastructureSubnetId: network.outputs.appsSubnetId
    workspaceName: monitoring.outputs.workspaceName
    registryServer: registry.outputs.loginServer
    vaultName: keyvault.outputs.vaultName
    databaseHost: postgres.outputs.host
    databaseName: databaseName
    storageAccountUrl: storage.outputs.accountUrl
    web: identity.outputs.web
    api: identity.outputs.api
    migrator: identity.outputs.migrator
    worker: identity.outputs.worker
    webImage: webImage
    apiImage: apiImage
    modelEndpoint: modelEndpoint
    modelDeployment: modelDeployment
    modelProvider: modelProvider
    geminiModel: geminiModel
    geminiReviewModel: geminiReviewModel
    templateAnalysisMaxCalls: templateAnalysisMaxCalls
    llmTpmBudget: llmTpmBudget
    emailFrom: emailFrom
    smtpHost: smtpHost
    smtpPort: smtpPort
    smtpUsername: smtpUsername
  }
}

// Identifiers for the bootstrap steps and the GitHub repository variables. None is a secret.
output registryName string = registryName
output vaultName string = keyvault.outputs.vaultName
output databaseHost string = postgres.outputs.host
output deployClientId string = identity.outputs.deploy.clientId
output tenantId string = subscription().tenantId
output apiIdentityName string = identity.outputs.api.name
output migratorIdentityName string = identity.outputs.migrator.name
output workerIdentityName string = identity.outputs.worker.name
