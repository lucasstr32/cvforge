// Container Apps environment, the web app (public), the api (internal), the worker (no ingress)
// and the manual migrations job. Each runs as its own identity. Secrets are Key Vault references,
// non-secrets are plain environment variables. Every app runs in single-revision mode.
// The environment runs inside the VNet, so the apps reach Postgres and Blob Storage privately.

param location string
param namePrefix string
@description('The delegated subnet the environment runs in.')
param infrastructureSubnetId string
param workspaceName string
param registryServer string
param vaultName string
param databaseHost string
param databaseName string
@description('The blob endpoint of the storage account. The api signs in with its identity.')
param storageAccountUrl string
@description('{ id, clientId } of each identity.')
param web object
param api object
param migrator object
param worker object
@description('Full image references. Empty means the public placeholder image (pass one).')
param webImage string
param apiImage string
@description('Azure OpenAI endpoint and deployment for the worker. The key is a vault reference.')
param modelEndpoint string
param modelDeployment string
@description('azure or gemini. It picks the env var that receives the model-api-key secret.')
param modelProvider string
param geminiModel string
param geminiReviewModel string
param templateAnalysisMaxCalls int
param llmTpmBudget int
@description('Email sender for invitations and resets. Identifiers only: the SMTP password is a vault reference.')
param emailFrom string
param smtpHost string
param smtpPort string
param smtpUsername string

var placeholderImage = 'mcr.microsoft.com/k8se/quickstart:latest' // listens on port 80
var webReal = !empty(webImage)
var apiReal = !empty(apiImage)
var secretBase = 'https://${vaultName}${environment().suffixes.keyvaultDns}/secrets/'
var webName = '${namePrefix}-web'
var apiName = '${namePrefix}-api'
// The public address. Set-password links in the emails point here.
var publicUrl = 'https://${webName}.${environment_.properties.defaultDomain}'

// The database user is the Postgres role named after each identity (see bootstrap.sql).
// verify-full checks the server's certificate, not only encrypts. The CA file is the image's own:
// sslrootcert=system did not find the system store with the psycopg wheel's bundled client library.
var dbQuery = '${databaseName}?sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt'
var appDatabaseUrl = 'postgresql+psycopg://${api.name}@${databaseHost}:5432/${dbQuery}'
var workerDatabaseUrl = 'postgresql+psycopg://${worker.name}@${databaseHost}:5432/${dbQuery}'
var migrationsDatabaseUrl ='postgresql+psycopg://${migrator.name}@${databaseHost}:5432/${dbQuery}'

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: workspaceName
}

// An existing environment cannot join a VNet in place: it must be recreated (docs/deployment.md).
resource environment_ 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${namePrefix}-env'
  location: location
  properties: {
    // internal false keeps the web app public; the api ingress stays internal to the environment.
    vnetConfiguration: { infrastructureSubnetId: infrastructureSubnetId, internal: false }
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: workspace.properties.customerId
        sharedKey: workspace.listKeys().primarySharedKey
      }
    }
  }
}

resource apiApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: apiName
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${api.id}': {} } }
  properties: {
    managedEnvironmentId: environment_.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      // Internal: reachable from the web app inside the environment, not from the internet.
      ingress: { external: false, targetPort: apiReal ? 8000 : 80, allowInsecure: false }
      registries: [{ server: registryServer, identity: api.id }]
      secrets: [
        { name: 'api-token-secret', keyVaultUrl: '${secretBase}api-token-secret', identity: api.id }
        { name: 'setup-code', keyVaultUrl: '${secretBase}setup-code', identity: api.id }
        { name: 'smtp-password', keyVaultUrl: '${secretBase}smtp-password', identity: api.id }
      ]
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiReal ? apiImage : placeholderImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'AUTH_MODE', value: 'password' }
            { name: 'ENV', value: 'production' }
            { name: 'AUTH_TOKEN_SECRET', secretRef: 'api-token-secret' }
            { name: 'AUTH_BOOTSTRAP_CODE', secretRef: 'setup-code' }
            { name: 'EMAIL_MODE', value: 'smtp' }
            { name: 'EMAIL_FROM', value: emailFrom }
            { name: 'APP_BASE_URL', value: publicUrl }
            { name: 'SMTP_HOST', value: smtpHost }
            { name: 'SMTP_PORT', value: smtpPort }
            { name: 'SMTP_USERNAME', value: smtpUsername }
            { name: 'SMTP_PASSWORD', secretRef: 'smtp-password' }
            { name: 'DATABASE_URL', value: appDatabaseUrl }
            { name: 'DB_AUTH', value: 'entra' }
            { name: 'AZURE_CLIENT_ID', value: api.clientId }
            { name: 'STORAGE_BACKEND', value: 'azure' }
            { name: 'AZURE_STORAGE_ACCOUNT_URL', value: storageAccountUrl }
          ]
          probes: apiReal ? [
            { type: 'Liveness', httpGet: { path: '/healthz', port: 8000 }, periodSeconds: 30 }
            { type: 'Readiness', httpGet: { path: '/healthz', port: 8000 }, periodSeconds: 10 }
          ] : []
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

resource webApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: webName
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${web.id}': {} } }
  properties: {
    managedEnvironmentId: environment_.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: webReal ? 3000 : 80, allowInsecure: false }
      registries: [{ server: registryServer, identity: web.id }]
      secrets: [
        { name: 'auth-secret', keyVaultUrl: '${secretBase}auth-secret', identity: web.id }
      ]
    }
    template: {
      containers: [
        {
          name: 'web'
          image: webReal ? webImage : placeholderImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'AUTH_MODE', value: 'password' }
            { name: 'AUTH_URL', value: publicUrl }
            { name: 'AUTH_TRUST_HOST', value: 'true' } // behind the Container Apps proxy
            { name: 'API_URL', value: 'https://${apiApp.properties.configuration.ingress.fqdn}' }
            { name: 'AUTH_SECRET', secretRef: 'auth-secret' }
          ]
          probes: webReal ? [
            { type: 'Liveness', httpGet: { path: '/healthz', port: 3000 }, periodSeconds: 30 }
            { type: 'Readiness', httpGet: { path: '/healthz', port: 3000 }, periodSeconds: 10 }
          ] : []
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

// Runs the job queue. It reuses the api image with another command and has no ingress.
// Always one replica: it polls the queue, so at zero replicas nothing would wake it up, and the
// queue's leases assume one worker at a time is the normal case.
resource workerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${namePrefix}-worker'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${worker.id}': {} } }
  properties: {
    managedEnvironmentId: environment_.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      registries: [{ server: registryServer, identity: worker.id }]
      secrets: [
        { name: 'model-api-key', keyVaultUrl: '${secretBase}model-api-key', identity: worker.id }
      ]
    }
    template: {
      // Time to finish the running job after SIGTERM. One model call with its retries can take
      // minutes, so the default 30 s is too short. 600 s is the Container Apps maximum.
      terminationGracePeriodSeconds: 600
      containers: [
        {
          name: 'worker'
          image: apiReal ? apiImage : placeholderImage
          command: apiReal ? ['python', '-m', 'reports_app.jobs'] : []
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'ENV', value: 'production' }
            { name: 'DATABASE_URL', value: workerDatabaseUrl }
            { name: 'DB_AUTH', value: 'entra' }
            { name: 'AZURE_CLIENT_ID', value: worker.clientId }
            { name: 'STORAGE_BACKEND', value: 'azure' }
            { name: 'AZURE_STORAGE_ACCOUNT_URL', value: storageAccountUrl }
            { name: 'LLM_MODE', value: 'live' }
            { name: 'AZURE_OPENAI_ENDPOINT', value: modelEndpoint }
            { name: 'AZURE_OPENAI_DEPLOYMENT', value: modelDeployment }
            { name: 'LLM_PROVIDER', value: modelProvider }
            { name: 'GEMINI_MODEL', value: geminiModel }
            { name: 'GEMINI_REVIEW_MODEL', value: geminiReviewModel }
            { name: 'TEMPLATE_ANALYSIS_MAX_CALLS', value: string(templateAnalysisMaxCalls) }
            { name: 'LLM_TPM_BUDGET', value: string(llmTpmBudget) }
            { name: modelProvider == 'gemini' ? 'GEMINI_API_KEY' : 'AZURE_OPENAI_API_KEY', secretRef: 'model-api-key' }
          ]
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

// Run by the deploy workflow before each release. It uses the api image and the schema owner.
resource migrationsJob 'Microsoft.App/jobs@2024-03-01' = {
  name: '${namePrefix}-migrate'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${migrator.id}': {} } }
  properties: {
    environmentId: environment_.id
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 600
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: registryServer, identity: migrator.id }]
    }
    template: {
      containers: [
        {
          name: 'migrate'
          image: apiReal ? apiImage : placeholderImage
          command: ['alembic', 'upgrade', 'head']
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'DATABASE_MIGRATIONS_URL', value: migrationsDatabaseUrl }
            { name: 'DB_AUTH', value: 'entra' }
            { name: 'AZURE_CLIENT_ID', value: migrator.clientId }
          ]
        }
      ]
    }
  }
}

output webUrl string = publicUrl
output webAppName string = webApp.name
output apiAppName string = apiApp.name
output workerAppName string = workerApp.name
output migrationsJobName string = migrationsJob.name
