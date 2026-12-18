"""Small Microsoft Graph helper shared by the infra scripts."""

import os
import subprocess

import httpx
from azure.identity import AzureCliCredential, AzureDeveloperCliCredential, ChainedTokenCredential

GRAPH_V1 = "https://graph.microsoft.com/v1.0"
GRAPH_BETA = "https://graph.microsoft.com/beta"
MCP_SCOPE = "mcp.access"


def graph_client() -> httpx.Client:
    tenant_id = os.environ["AZURE_TENANT_ID"]
    credential = ChainedTokenCredential(
        AzureDeveloperCliCredential(tenant_id=tenant_id), AzureCliCredential(tenant_id=tenant_id)
    )
    token = credential.get_token("https://graph.microsoft.com/.default").token
    return httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=30)


def check(response: httpx.Response) -> dict:
    if response.is_error:
        request = response.request
        raise RuntimeError(f"{request.method} {request.url} -> {response.status_code}: {response.text}")
    return response.json() if response.content else {}


def update_azd_env(name: str, value: str) -> None:
    subprocess.run(["azd", "env", "set", name, value], check=True)
