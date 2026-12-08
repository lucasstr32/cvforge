// Private blob storage. Shared-key access is off, so only Entra identities can read or write.
// The blob endpoint is reachable only through the private endpoint. The containers are created
// through the management plane, so they still deploy.

param location string
param storageName string
param blobContributorPrincipalIds array
param endpointSubnetId string
param dnsZoneId string

var blobDataContributor = 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'

resource account 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageName
  location: location
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    allowSharedKeyAccess: false
    allowBlobPublicAccess: false
    defaultToOAuthAuthentication: true
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    publicNetworkAccess: 'Disabled'
    networkAcls: { defaultAction: 'Deny', bypass: 'None' }
  }
}

module privateEndpoint 'private-endpoint.bicep' = {
  name: '${storageName}-pe'
  params: {
    name: '${storageName}-pe'
    location: location
    subnetId: endpointSubnetId
    targetId: account.id
    groupId: 'blob'
    dnsZoneId: dnsZoneId
  }
}

// The address of the blob endpoint, for the apps' settings. Not a secret.
output accountUrl string = 'https://${account.name}.blob.${environment().suffixes.storage}'

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: account
  name: 'default'
}

resource containers 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = [for name in ['templates', 'cvs', 'reports']: {
  parent: blobService
  name: name
  properties: { publicAccess: 'None' }
}]

resource contributors 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for principalId in blobContributorPrincipalIds: {
  name: guid(account.id, principalId, blobDataContributor)
  scope: account
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', blobDataContributor)
    principalId: principalId
    principalType: 'ServicePrincipal'
  }
}]
