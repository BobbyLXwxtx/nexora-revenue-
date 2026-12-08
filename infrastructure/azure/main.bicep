targetScope = 'resourceGroup'

@description('Must remain false until the CEO separately authorizes Azure spending and deployment.')
param deployResources bool = false

@description('Azure region. Canada Central is a candidate, not an Alberta data-residency guarantee.')
param location string = 'canadacentral'

@minLength(2)
@maxLength(10)
param environmentName string = 'dev'

@minLength(3)
@maxLength(12)
param namePrefix string = 'nexora'

@description('App Service SKU. This existing API baseline is not enabled by default.')
param appServiceSkuName string = 'B1'

@description('Separate, explicit opt-in for authenticated GitHub event ingress. Requires deployResources=true and a configured Key Vault secret.')
param enableGithubWebhook bool = false

@description('Key Vault secret URI containing the GitHub webhook HMAC secret. Only referenced when webhook ingress is enabled.')
param githubWebhookSecretUri string = '__NOT_CONFIGURED__'

@description('Private PostgreSQL Flexible Server FQDN for the isolated event-ingress role.')
param engineeringIngressDatabaseHost string = '__NOT_CONFIGURED__'

@description('Database containing the append-only GitHub receipt schema.')
param engineeringIngressDatabaseName string = '__NOT_CONFIGURED__'

@description('CA bundle path inside the App Service runtime image.')
param engineeringIngressDatabaseCaPath string = '/etc/ssl/certs/ca-certificates.crt'

@description('Create the scheduled-cycle user-assigned identity without enabling the schedule, so its PostgreSQL principal can be provisioned first.')
param createCycleJobIdentity bool = false

@description('Separate, explicit opt-in for the scheduled autonomous engineering cycle. Requires deployResources=true and createCycleJobIdentity=true.')
param enableCycleJob bool = false

@description('Immutable ACR image reference for the scheduler. Use a digest-pinned image, never latest.')
param cycleJobImage string = '__NOT_CONFIGURED__'

@description('Existing Azure Container Registry name and login server shared by the API and cycle job.')
param containerRegistryName string = '__NOT_CONFIGURED__'
param containerRegistryServer string = '__NOT_CONFIGURED__'

@description('Immutable, digest-pinned API container image in the existing registry. Build from Dockerfile.api.')
param apiContainerImage string = '__NOT_CONFIGURED__'

@description('Existing subnet delegated to Microsoft.Web/serverFarms for App Service regional VNet integration.')
param apiVnetIntegrationSubnetId string = '__NOT_CONFIGURED__'

@description('Existing dedicated infrastructure subnet ID delegated to Microsoft.App/environments. A private VNet is mandatory for the hosted cycle job.')
param cycleJobInfrastructureSubnetId string = '__NOT_CONFIGURED__'

@description('Private Azure Database for PostgreSQL Flexible Server FQDN, configured for Entra authentication.')
param cycleJobDatabaseHost string = '__NOT_CONFIGURED__'

@description('Database name containing the NEXORA control-plane schema.')
param cycleJobDatabaseName string = '__NOT_CONFIGURED__'

@description('CA bundle path inside the runtime image. TLS mode is verify-full.')
param cycleJobDatabaseCaPath string = '/etc/ssl/certs/ca-certificates.crt'

// This template deliberately requires a pre-existing private network, registry, image,
// and DBA-created Entra database principal before the scheduled job can be enabled.
var suffix = uniqueString(subscription().id, resourceGroup().id, environmentName)
var workspaceName = '${namePrefix}-${environmentName}-logs-${suffix}'
var insightsName = '${namePrefix}-${environmentName}-appi-${suffix}'
var vaultName = '${namePrefix}-${environmentName}-kv-${suffix}'
var planName = '${namePrefix}-${environmentName}-plan'
var appName = '${namePrefix}-${environmentName}-api-${suffix}'
var containerAppsEnvironmentName = '${namePrefix}-${environmentName}-jobs-${suffix}'
var cycleJobName = '${namePrefix}-${environmentName}-cycle-${suffix}'
var cycleJobIdentityName = '${namePrefix}-${environmentName}-cycle-id-${suffix}'

var commonTags = {
  application: 'NEXORA Revenue'
  environment: environmentName
  managedBy: 'Bicep'
  spendingApproval: 'not-authorized'
  production: 'false'
}

resource workspace 'Microsoft.OperationalInsights/workspaces@2022-10-01' = if (deployResources) {
  name: workspaceName
  location: location
  tags: commonTags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
    features: {
      enableLogAccessUsingOnlyResourcePermissions: true
    }
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = if (deployResources) {
  name: insightsName
  location: location
  kind: 'web'
  tags: commonTags
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: workspace.id
    DisableIpMasking: false
    publicNetworkAccessForIngestion: 'Enabled'
    publicNetworkAccessForQuery: 'Enabled'
  }
}

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = if (deployResources) {
  name: vaultName
  location: location
  tags: commonTags
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
    enablePurgeProtection: true
    publicNetworkAccess: 'Disabled'
    networkAcls: {
      bypass: 'None'
      defaultAction: 'Deny'
      ipRules: []
      virtualNetworkRules: []
    }
  }
}

resource appServicePlan 'Microsoft.Web/serverfarms@2023-12-01' = if (deployResources) {
  name: planName
  location: location
  kind: 'linux'
  tags: commonTags
  sku: {
    name: appServiceSkuName
    tier: 'Basic'
    size: appServiceSkuName
    family: 'B'
    capacity: 1
  }
  properties: {
    reserved: true
  }
}

resource apiApp 'Microsoft.Web/sites@2023-12-01' = if (deployResources) {
  name: appName
  location: location
  kind: 'app,linux'
  tags: commonTags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: appServicePlan.id
    virtualNetworkSubnetId: apiVnetIntegrationSubnetId
    httpsOnly: true
    clientAffinityEnabled: false
    siteConfig: {
      linuxFxVersion: 'DOCKER|${apiContainerImage}'
      acrUseManagedIdentityCreds: true
      vnetRouteAllEnabled: true
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      http20Enabled: true
      alwaysOn: true
      healthCheckPath: '/healthz'
      ipSecurityRestrictions: []
      ipSecurityRestrictionsDefaultAction: 'Deny'
      scmIpSecurityRestrictions: []
      scmIpSecurityRestrictionsDefaultAction: 'Deny'
      scmIpSecurityRestrictionsUseMain: true
      appSettings: [
        {
          name: 'NEXORA_ENV'
          value: environmentName
        }
        {
          name: 'NEXORA_TWILIO_ENABLED'
          value: 'false'
        }
        {
          name: 'NEXORA_CRM_API_ENABLED'
          value: 'false'
        }
        {
          name: 'NEXORA_GRAPH_MAIL_ENABLED'
          value: 'false'
        }
        {
          name: 'NEXORA_GITHUB_WEBHOOK_ENABLED'
          value: enableGithubWebhook ? 'true' : 'false'
        }
        {
          name: 'NEXORA_GITHUB_WEBHOOK_REPOSITORY'
          value: 'BobbyLXwxtx/nexora-revenue-'
        }
        {
          name: 'NEXORA_GITHUB_WEBHOOK_SECRET'
          value: enableGithubWebhook ? '@Microsoft.KeyVault(SecretUri=${githubWebhookSecretUri})' : ''
        }
        {
          name: 'NEXORA_ENGINEERING_INGRESS_AUTH_MODE'
          value: 'entra'
        }
        {
          name: 'NEXORA_ENGINEERING_INGRESS_DATABASE_HOST'
          value: engineeringIngressDatabaseHost
        }
        {
          name: 'NEXORA_ENGINEERING_INGRESS_DATABASE_PORT'
          value: '5432'
        }
        {
          name: 'NEXORA_ENGINEERING_INGRESS_DATABASE_NAME'
          value: engineeringIngressDatabaseName
        }
        {
          name: 'NEXORA_ENGINEERING_INGRESS_DATABASE_USER'
          value: appName
        }
        {
          name: 'NEXORA_ENGINEERING_INGRESS_DATABASE_SSLROOTCERT'
          value: engineeringIngressDatabaseCaPath
        }
        {
          name: 'WEBSITES_PORT'
          value: '8000'
        }
      ]
    }
  }
}

resource apiAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployResources) {
  name: guid(containerRegistry.id, apiApp.id, 'AcrPull')
  scope: containerRegistry
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '7f951dda-4ed3-4680-a7ca-43fe172d538d'
    )
    principalId: apiApp!.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource apiWebhookKeyVaultRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployResources && enableGithubWebhook) {
  name: guid(keyVault.id, apiApp.id, 'KeyVaultSecretsUser')
  scope: keyVault
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '4633458b-17de-408a-b874-0445c86b69e6'
    )
    principalId: apiApp!.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource cycleJobIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = if (deployResources && (createCycleJobIdentity || enableCycleJob)) {
  name: cycleJobIdentityName
  location: location
  tags: commonTags
}

resource containerRegistry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: containerRegistryName
}

resource cycleEnvironment 'Microsoft.App/managedEnvironments@2024-03-01' = if (deployResources && enableCycleJob && createCycleJobIdentity) {
  name: containerAppsEnvironmentName
  location: location
  tags: union(commonTags, {
    purpose: 'scheduled-engineering-cycle'
  })
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: workspace!.properties.customerId
        sharedKey: workspace!.listKeys().primarySharedKey
      }
    }
    vnetConfiguration: {
      infrastructureSubnetId: cycleJobInfrastructureSubnetId
      internal: true
    }
  }
}

resource cycleJob 'Microsoft.App/jobs@2024-03-01' = if (deployResources && enableCycleJob && createCycleJobIdentity) {
  name: cycleJobName
  location: location
  tags: union(commonTags, {
    purpose: '15-minute-governed-engineering-cycle'
  })
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${cycleJobIdentity!.id}': {}
    }
  }
  properties: {
    environmentId: cycleEnvironment.id
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 900
      replicaRetryLimit: 0
      scheduleTriggerConfig: {
        cronExpression: '*/15 * * * *'
        parallelism: 1
        replicaCompletionCount: 1
      }
      registries: [
        {
          server: containerRegistryServer
          identity: cycleJobIdentity!.id
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'nexora-engineering-cycle'
          image: cycleJobImage
          command: [
            'python'
          ]
          args: [
            '-m'
            'control_plane.continuous_cycle_cli'
          ]
          env: [
            {
              name: 'NEXORA_ENV'
              value: environmentName
            }
            {
              name: 'NEXORA_DECISION_AUTH_MODE'
              value: 'entra'
            }
            {
              name: 'NEXORA_DECISION_DATABASE_HOST'
              value: cycleJobDatabaseHost
            }
            {
              name: 'NEXORA_DECISION_DATABASE_PORT'
              value: '5432'
            }
            {
              name: 'NEXORA_DECISION_DATABASE_NAME'
              value: cycleJobDatabaseName
            }
            {
              name: 'NEXORA_DECISION_DATABASE_USER'
              value: cycleJobIdentityName
            }
            {
              name: 'NEXORA_AZURE_MANAGED_IDENTITY_CLIENT_ID'
              value: cycleJobIdentity!.properties.clientId
            }
            {
              name: 'NEXORA_DECISION_DATABASE_SSLROOTCERT'
              value: cycleJobDatabaseCaPath
            }
            {
              name: 'NEXORA_CYCLE_MAX_OBSERVATIONS'
              value: '100'
            }
            {
              name: 'NEXORA_CYCLE_TRIGGER_SOURCE'
              value: 'interval'
            }
          ]
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
        }
      ]
    }
  }
}

resource cycleAcrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployResources && enableCycleJob && createCycleJobIdentity) {
  name: guid(containerRegistry.id, cycleJob.id, 'AcrPull')
  scope: containerRegistry
  properties: {
    roleDefinitionId: subscriptionResourceId(
      'Microsoft.Authorization/roleDefinitions',
      '7f951dda-4ed3-4680-a7ca-43fe172d538d'
    )
    principalId: cycleJobIdentity!.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

output deploymentEnabled bool = deployResources
output region string = location
output appName string = deployResources ? apiApp!.name : ''
output keyVaultName string = deployResources ? keyVault!.name : ''
output appInsightsName string = deployResources ? appInsights!.name : ''
output logWorkspaceName string = deployResources ? workspace!.name : ''
output githubWebhookEnabled bool = deployResources && enableGithubWebhook
output apiManagedIdentityPrincipalId string = deployResources ? apiApp!.identity.principalId : ''
output cycleJobIdentityName string = deployResources && (createCycleJobIdentity || enableCycleJob) ? cycleJobIdentity!.name : ''
output cycleJobIdentityClientId string = deployResources && (createCycleJobIdentity || enableCycleJob) ? cycleJobIdentity!.properties.clientId : ''
output cycleJobIdentityPrincipalId string = deployResources && (createCycleJobIdentity || enableCycleJob) ? cycleJobIdentity!.properties.principalId : ''
output autonomousCycleJobEnabled bool = deployResources && enableCycleJob && createCycleJobIdentity
output autonomousCycleJobName string = deployResources && enableCycleJob && createCycleJobIdentity ? cycleJob!.name : ''
output autonomousCycleScheduleUtc string = deployResources && enableCycleJob && createCycleJobIdentity ? '*/15 * * * *' : ''
