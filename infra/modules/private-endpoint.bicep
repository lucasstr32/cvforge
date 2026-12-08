// A private endpoint for one service, and the DNS record that points the service's normal hostname
// at it. Inside the VNet the hostname resolves to the private IP, so TLS verify-full still matches
// the certificate.

param name string
param location string
param subnetId string
param targetId string
@description('The sub-resource to reach: postgresqlServer, blob, ...')
param groupId string
param dnsZoneId string

resource endpoint 'Microsoft.Network/privateEndpoints@2024-05-01' = {
  name: name
  location: location
  properties: {
    subnet: { id: subnetId }
    privateLinkServiceConnections: [
      { name: name, properties: { privateLinkServiceId: targetId, groupIds: [groupId] } }
    ]
  }
}

resource dnsGroup 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2024-05-01' = {
  parent: endpoint
  name: 'default'
  properties: {
    privateDnsZoneConfigs: [
      { name: 'config', properties: { privateDnsZoneId: dnsZoneId } }
    ]
  }
}
