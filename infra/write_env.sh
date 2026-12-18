#!/bin/sh
# Writes a .env file for running the server locally against the same Entra app registration.
set -e
{
  echo "AZURE_TENANT_ID=$(azd env get-value AZURE_TENANT_ID)"
  echo "ENTRA_CLIENT_ID=$(azd env get-value ENTRA_CLIENT_ID)"
} > .env
