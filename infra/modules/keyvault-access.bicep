// Grants "Key Vault Secrets User" on single secrets, never on the whole vault. Each secret must
// already exist (set by hand after the first pass).

param vaultName string
@description('Array of { secretName, principalId }.')
param grants array

var readerRoleId = '4633458b-17de-408a-b874-0445c86b69e6'

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: vaultName
}

resource secrets 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = [for grant in grants: {
  parent: vault
  name: grant.secretName
}]

resource assignments 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (grant, i) in grants: {
  name: guid(secrets[i].id, grant.principalId, readerRoleId)
  scope: secrets[i]
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', readerRoleId)
    principalId: grant.principalId
    principalType: 'ServicePrincipal'
  }
}]
