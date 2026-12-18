param name string
param location string = resourceGroup().location
param tags object = {}

param identityName string
param containerAppsEnvironmentName string
param containerRegistryName string
param serviceName string = 'server'
param exists bool

param customDomainName string = ''
param customDomainCertificateId string = ''

@description('Environment variables for the container')
param env array = []

module app 'core/host/container-app-upsert.bicep' = {
  name: '${serviceName}-container-app-module'
  params: {
    name: name
    location: location
    tags: union(tags, { 'azd-service-name': serviceName })
    identityName: identityName
    exists: exists
    containerAppsEnvironmentName: containerAppsEnvironmentName
    containerRegistryName: containerRegistryName
    // Keep one replica warm: cold starts can time out MCP clients during OAuth discovery.
    containerMinReplicas: 1
    containerMaxReplicas: 1
    ingressEnabled: true
    env: env
    targetPort: 8000
    customDomainName: customDomainName
    customDomainCertificateId: customDomainCertificateId
    probes: [
      {
        type: 'Startup'
        httpGet: {
          path: '/health'
          port: 8000
        }
        initialDelaySeconds: 3
        periodSeconds: 3
        failureThreshold: 60
      }
      {
        type: 'Readiness'
        httpGet: {
          path: '/health'
          port: 8000
        }
        periodSeconds: 5
        failureThreshold: 3
      }
    ]
  }
}

output name string = app.outputs.name
output hostName string = app.outputs.hostName
output uri string = app.outputs.uri
output imageName string = app.outputs.imageName
output customDomainVerificationId string = app.outputs.customDomainVerificationId
