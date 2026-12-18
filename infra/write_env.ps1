# Writes a .env file for running the server locally against the same Entra app registration.
$tenantId = azd env get-value AZURE_TENANT_ID
$clientId = azd env get-value ENTRA_CLIENT_ID
Set-Content -Path .env -Value @("AZURE_TENANT_ID=$tenantId", "ENTRA_CLIENT_ID=$clientId")
