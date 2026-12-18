#!/bin/sh
# Binds a custom domain with a free managed certificate to the deployed Container App,
# then stores it in the azd environment so future `azd provision` runs keep it.
#
# Before running, create these DNS records (values come from `azd env get-values`):
#   CNAME  <subdomain>        -> SERVICE_SERVER_HOSTNAME
#   TXT    asuid.<subdomain>  -> SERVICE_SERVER_DOMAIN_VERIFICATION_ID
#
# Usage: ./infra/bind_custom_domain.sh mcp.contoso.com
set -e

DOMAIN="${1:-$(azd env get-value MCP_CUSTOM_DOMAIN 2>/dev/null || true)}"
if [ -z "$DOMAIN" ]; then
  echo "Usage: $0 <custom-domain>" >&2
  exit 1
fi

RESOURCE_GROUP=$(azd env get-value AZURE_RESOURCE_GROUP)
APP_NAME=$(azd env get-value SERVICE_SERVER_NAME)
ENVIRONMENT=$(azd env get-value AZURE_CONTAINER_ENVIRONMENT_NAME)

echo "Adding $DOMAIN to $APP_NAME..."
az containerapp hostname add \
  --resource-group "$RESOURCE_GROUP" \
  --name "$APP_NAME" \
  --hostname "$DOMAIN" \
  --output none

echo "Binding a managed certificate (this can take a few minutes while the certificate is issued)..."
az containerapp hostname bind \
  --resource-group "$RESOURCE_GROUP" \
  --name "$APP_NAME" \
  --environment "$ENVIRONMENT" \
  --hostname "$DOMAIN" \
  --validation-method CNAME \
  --output none

CERTIFICATE_ID=$(az containerapp hostname list \
  --resource-group "$RESOURCE_GROUP" \
  --name "$APP_NAME" \
  --query "[?name=='$DOMAIN'].certificateId | [0]" \
  --output tsv)

azd env set MCP_CUSTOM_DOMAIN "$DOMAIN"
azd env set MCP_CUSTOM_DOMAIN_CERTIFICATE_ID "$CERTIFICATE_ID"

echo "Bound $DOMAIN with certificate $CERTIFICATE_ID"
echo "Next, run 'azd up' to set the App ID URI to https://$DOMAIN/mcp and switch the server to CIMD mode."
