// Key Vault in RBAC mode. It holds no secret here: the developer sets the values by hand, and
// keyvault-access.bicep grants each app its own secrets only.

param location string
param vaultName string
param adminPrincipalId string

var officerRoleId = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: vaultName
  location: location
  properties: {
    sku: { family: 'A', name: 'standard' }
    tenantId: subscription().tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
  }
}

// An RBAC vault gives even the subscription owner no secret access, so the developer gets it here.
resource adminOfficer 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(vault.id, adminPrincipalId, officerRoleId)
  scope: vault
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', officerRoleId)
    principalId: adminPrincipalId
    principalType: 'User'
  }
}

output vaultName string = vault.name
