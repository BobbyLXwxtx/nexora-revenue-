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

@description('App Service SKU. No resources are created while deployResources is false.')
param appServiceSkuName string = 'B1'

@description('Unique suffix for globally unique resource names.')
var suffix = uniqueString(subscription().id, resourceGroup().id, environmentName)
var workspaceName = '${namePrefix}-${environmentName}-logs-${suffix}'
var insightsName = '${namePrefix}-${environmentName}-appi-${suffix}'
var vaultName = '${namePrefix}-${environmentName}-kv-${suffix}'
var planName = '${namePrefix}-${environmentName}-plan'
var appName = '${namePrefix}-${environmentName}-api-${suffix}'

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
    publicNetworkAccess: 'Enabled'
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
    httpsOnly: true
    clientAffinityEnabled: false
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      http20Enabled: true
      alwaysOn: false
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
          name: 'WEBSITE_RUN_FROM_PACKAGE'
          value: '1'
        }
      ]
    }
  }
}

output deploymentEnabled bool = deployResources
output region string = location
output appName string = deployResources ? apiApp.name : ''
output keyVaultName string = deployResources ? keyVault.name : ''
output appInsightsName string = deployResources ? appInsights.name : ''
output logWorkspaceName string = deployResources ? workspace.name : ''
