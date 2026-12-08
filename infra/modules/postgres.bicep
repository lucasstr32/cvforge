// PostgreSQL Flexible Server, Entra sign-in only. No password exists on this server.
// The Entra admin is set once by hand (see the bootstrap): putting it in this template made every
// later deployment fail, because the server refuses to create an admin that already exists.
// Reachable through its private endpoint only. Public access exists just while adminIpAddress is
// set, for the one-off bootstrap.

param location string
param serverName string
param databaseName string
param endpointSubnetId string
param dnsZoneId string
@description('Your public IP, only for the one-off bootstrap. Empty: the server has no public access.')
param adminIpAddress string = ''

resource server 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: serverName
  location: location
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '16'
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    authConfig: {
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Disabled'
      tenantId: subscription().tenantId
    }
    network: { publicNetworkAccess: empty(adminIpAddress) ? 'Disabled' : 'Enabled' }
  }
}

resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: server
  name: databaseName
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
}

// Refuse connections without TLS.
resource requireTls 'Microsoft.DBforPostgreSQL/flexibleServers/configurations@2024-08-01' = {
  parent: server
  name: 'require_secure_transport'
  dependsOn: [database]
  properties: { value: 'on', source: 'user-override' }
}

// Lets the developer's one IP in for the bootstrap. Only exists while adminIpAddress is set.
resource adminBootstrap 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = if (!empty(adminIpAddress)) {
  parent: server
  name: 'AdminBootstrap'
  dependsOn: [requireTls]
  properties: { startIpAddress: adminIpAddress, endIpAddress: adminIpAddress }
}

// The apps reach the server through this endpoint. The server handles one change at a time, so it
// waits for the configuration and the firewall rule.
module privateEndpoint 'private-endpoint.bicep' = {
  name: '${serverName}-pe'
  dependsOn: [requireTls, adminBootstrap]
  params: {
    name: '${serverName}-pe'
    location: location
    subnetId: endpointSubnetId
    targetId: server.id
    groupId: 'postgresqlServer'
    dnsZoneId: dnsZoneId
  }
}

output host string = server.properties.fullyQualifiedDomainName
