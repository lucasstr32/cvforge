// Log Analytics only. Application Insights is deferred; the apps log JSON to stdout.

param location string
param workspaceName string

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: workspaceName
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    // A daily cap keeps a logging loop from becoming a bill.
    workspaceCapping: { dailyQuotaGb: 1 }
  }
}

output workspaceName string = workspace.name
