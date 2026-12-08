// The virtual network: one subnet for the Container Apps environment, one for the private
// endpoints of Postgres and Blob Storage, and the private DNS zones that name those endpoints.

param location string
param namePrefix string

var postgresZoneName = 'privatelink.postgres.database.azure.com' // standard Postgres privatelink zone name, set by hand (docs/deployment.md)
var blobZoneName = 'privatelink.blob.${environment().suffixes.storage}'

// The subnets are declared inline: separate subnet resources can race with each other on update.
resource vnet 'Microsoft.Network/virtualNetworks@2024-05-01' = {
  name: '${namePrefix}-vnet'
  location: location
  properties: {
    addressSpace: { addressPrefixes: ['10.0.0.0/16'] }
    subnets: [
      {
        name: 'apps'
        properties: {
          addressPrefix: '10.0.0.0/23'
          // The Container Apps workload-profiles environment needs this delegation.
          delegations: [
            { name: 'containerapps', properties: { serviceName: 'Microsoft.App/environments' } }
          ]
        }
      }
      {
        name: 'endpoints'
        properties: { addressPrefix: '10.0.2.0/24' }
      }
    ]
  }
}

resource postgresZone 'Microsoft.Network/privateDnsZones@2020-06-01' = {
  name: postgresZoneName
  location: 'global'
}

resource blobZone 'Microsoft.Network/privateDnsZones@2020-06-01' = {
  name: blobZoneName
  location: 'global'
}

// Links make the zones answer inside the VNet only. No auto-registration of VM names.
resource postgresLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = {
  parent: postgresZone
  name: '${namePrefix}-postgres-link'
  location: 'global'
  properties: { registrationEnabled: false, virtualNetwork: { id: vnet.id } }
}

resource blobLink 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2020-06-01' = {
  parent: blobZone
  name: '${namePrefix}-blob-link'
  location: 'global'
  properties: { registrationEnabled: false, virtualNetwork: { id: vnet.id } }
}

output appsSubnetId string = resourceId('Microsoft.Network/virtualNetworks/subnets', vnet.name, 'apps')
output endpointsSubnetId string = resourceId('Microsoft.Network/virtualNetworks/subnets', vnet.name, 'endpoints')
output postgresDnsZoneId string = postgresZone.id
output blobDnsZoneId string = blobZone.id
