// One user-assigned identity per app and one for the migrations job, plus the deploy
// identity that GitHub Actions signs in as.

param location string
param namePrefix string
param githubRepo string

// Built-in role IDs.
var containerAppsContributor = '358470bc-b998-42bd-ab17-a7e34c199c0f'
var managedIdentityOperator = 'f1a07417-d97a-45cb-824c-7a7467783830'
var resourceReader = 'acdd72a7-3385-48ef-bd42-f606fba81ae7'
var containerAppsJobsContributor = '4e3d2b60-56ae-4dc6-a233-09c8e5a82e68'

resource web 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${namePrefix}-id-web'
  location: location
}

resource api 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${namePrefix}-id-api'
  location: location
}

resource migrator 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${namePrefix}-id-migrator'
  location: location
}

resource worker 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${namePrefix}-id-worker'
  location: location
}

resource deploy 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${namePrefix}-id-deploy'
  location: location
}

// Only a workflow running on the main branch of this repository can use the deploy identity.
resource deployFederation 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: deploy
  name: 'github-main'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    subject: 'repo:${githubRepo}:ref:refs/heads/main'
    audiences: ['api://AzureADTokenExchange']
  }
}

// Update the apps and the job in this resource group.
resource deployContributor 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, deploy.id, containerAppsContributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', containerAppsContributor)
    principalId: deploy.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// The app role above does not cover jobs, and the deploy updates and starts the migrations job.
resource deployJobs 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, deploy.id, containerAppsJobsContributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', containerAppsJobsContributor)
    principalId: deploy.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Read-only. Without it the workflow cannot even list the registry it pushes to.
resource deployReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, deploy.id, resourceReader)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', resourceReader)
    principalId: deploy.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Changing an app that runs as an identity needs the right to assign that identity. Granted on
// the app and job identities only, never on the deploy identity itself or the whole group.
resource webOperator 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(web.id, deploy.id, managedIdentityOperator)
  scope: web
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', managedIdentityOperator)
    principalId: deploy.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource apiOperator 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(api.id, deploy.id, managedIdentityOperator)
  scope: api
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', managedIdentityOperator)
    principalId: deploy.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource migratorOperator 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(migrator.id, deploy.id, managedIdentityOperator)
  scope: migrator
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', managedIdentityOperator)
    principalId: deploy.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource workerOperator 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(worker.id, deploy.id, managedIdentityOperator)
  scope: worker
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', managedIdentityOperator)
    principalId: deploy.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

output web object ={ id: web.id, name: web.name, principalId: web.properties.principalId, clientId: web.properties.clientId }
output api object = { id: api.id, name: api.name, principalId: api.properties.principalId, clientId: api.properties.clientId }
output migrator object = { id: migrator.id, name: migrator.name, principalId: migrator.properties.principalId, clientId: migrator.properties.clientId }
output worker object = { id: worker.id, name: worker.name, principalId: worker.properties.principalId, clientId: worker.properties.clientId }
output deploy object ={ id: deploy.id, name: deploy.name, principalId: deploy.properties.principalId, clientId: deploy.properties.clientId }
