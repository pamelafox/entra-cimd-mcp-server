targetScope = 'subscription'

@minLength(1)
@maxLength(64)
@description('Name which is used to generate a short unique hash for each resource')
param name string

@minLength(1)
@description('Primary location for all resources')
param location string

param serverExists bool = false

@description('Client ID of the Entra app registration for the MCP server (created by infra/auth_init.py)')
param entraClientId string = ''

@description('Custom domain for the MCP server, e.g. mcp.contoso.com. Its parent domain must be verified in the Entra tenant.')
param customDomainName string = ''

@description('Resource ID of the managed certificate bound to customDomainName (set by infra/bind_custom_domain.sh)')
param customDomainCertificateId string = ''

var resourceToken = toLower(uniqueString(subscription().id, name, location))
var tags = { 'azd-env-name': name }
var prefix = '${name}-${resourceToken}'

resource resourceGroup 'Microsoft.Resources/resourceGroups@2021-04-01' = {
  name: '${name}-rg'
  location: location
  tags: tags
}

module logAnalyticsWorkspace 'br/public:avm/res/operational-insights/workspace:0.7.0' = {
  name: 'loganalytics'
  scope: resourceGroup
  params: {
    name: '${prefix}-loganalytics'
    location: location
    tags: tags
    skuName: 'PerGB2018'
    dataRetention: 30
    useResourcePermissions: true
  }
}

module containerApps 'core/host/container-apps.bicep' = {
  name: 'container-apps'
  scope: resourceGroup
  params: {
    name: 'app'
    location: location
    tags: tags
    containerAppsEnvironmentName: '${prefix}-containerapps-env'
    containerRegistryName: '${take(replace(prefix, '-', ''), 42)}registry'
    logAnalyticsWorkspaceName: logAnalyticsWorkspace.outputs.name
    usePrivateIngress: false
  }
}

var containerAppName = replace('${take(prefix, 15)}-server', '--', '-')
var defaultBaseUrl = 'https://${containerAppName}.${containerApps.outputs.defaultDomain}'
// The MCP endpoint URL is the OAuth resource identifier, so it must use the custom domain once one is bound.
var mcpServerBaseUrl = empty(customDomainName) ? defaultBaseUrl : 'https://${customDomainName}'
var serverIdentityName = '${prefix}-id-server'

module serverIdentity 'br/public:avm/res/managed-identity/user-assigned-identity:0.4.0' = {
  name: 'server-identity'
  scope: resourceGroup
  params: {
    name: serverIdentityName
    location: location
    tags: tags
  }
}

module server 'server.bicep' = {
  name: 'server'
  scope: resourceGroup
  params: {
    name: containerAppName
    location: location
    tags: tags
    identityName: serverIdentity.outputs.name
    containerAppsEnvironmentName: containerApps.outputs.environmentName
    containerRegistryName: containerApps.outputs.registryName
    exists: serverExists
    customDomainName: customDomainName
    customDomainCertificateId: customDomainCertificateId
    env: [
      { name: 'RUNNING_IN_PRODUCTION', value: 'true' }
      { name: 'AZURE_TENANT_ID', value: tenant().tenantId }
      { name: 'ENTRA_CLIENT_ID', value: entraClientId }
      { name: 'MCP_SERVER_BASE_URL', value: mcpServerBaseUrl }
      // CIMD requires the App ID URI to equal the MCP endpoint URL, which needs a verified custom domain.
      { name: 'ENTRA_IDENTIFIER_URI', value: empty(customDomainName) ? '' : '${mcpServerBaseUrl}/mcp' }
    ]
  }
}

output AZURE_LOCATION string = location
output AZURE_TENANT_ID string = tenant().tenantId
output AZURE_RESOURCE_GROUP string = resourceGroup.name

output SERVICE_SERVER_NAME string = server.outputs.name
output SERVICE_SERVER_URI string = server.outputs.uri
output SERVICE_SERVER_IMAGE_NAME string = server.outputs.imageName

output AZURE_CONTAINER_ENVIRONMENT_NAME string = containerApps.outputs.environmentName
output AZURE_CONTAINER_REGISTRY_ENDPOINT string = containerApps.outputs.registryLoginServer
output AZURE_CONTAINER_REGISTRY_NAME string = containerApps.outputs.registryName

// DNS values needed to bind a custom domain (see README)
output SERVICE_SERVER_HOSTNAME string = server.outputs.hostName
output SERVICE_SERVER_DOMAIN_VERIFICATION_ID string = server.outputs.customDomainVerificationId

output MCP_SERVER_BASE_URL string = mcpServerBaseUrl
output MCP_SERVER_URL string = '${mcpServerBaseUrl}/mcp'
