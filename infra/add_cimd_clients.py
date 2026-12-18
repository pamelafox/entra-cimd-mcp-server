"""
Admin script: pre-approve CIMD clients for the MCP server (the "strict posture" in Entra's docs).

For each client metadata document URL, this:
1. Creates the tenant-local agent identity for the CIMD client, if it doesn't exist yet.
2. Grants it the MCP server's `mcp.access` scope for all users (admin consent).
3. Grants it the basic sign-in scopes `openid profile offline_access` on Microsoft Graph for all users.

Requires a Global Administrator, or Agent ID Administrator/AI Administrator plus
Cloud Application Administrator. Uses Microsoft Graph beta APIs for agent identities (preview).

Usage:
    uv run python infra/add_cimd_clients.py                 # all known clients
    uv run python infra/add_cimd_clients.py claude mcpjam   # selected known clients
    uv run python infra/add_cimd_clients.py https://example.com/client.json
"""

import argparse
import os

from dotenv_azd import load_azd_env
from graph import GRAPH_BETA, GRAPH_V1, MCP_SCOPE, check, graph_client

KNOWN_CLIENTS = {
    "claude": ("Claude", "https://claude.ai/oauth/mcp-oauth-client-metadata"),
    "claude-code": ("Claude Code", "https://claude.ai/oauth/claude-code-client-metadata"),
    "codex": ("Codex", "https://chatgpt.com/oauth/codex/client.json"),
    "mcpjam": ("MCPJam", "https://www.mcpjam.com/.well-known/oauth/client-metadata.json"),
}
GRAPH_APP_ID = "00000003-0000-0000-c000-000000000000"
GRAPH_SIGN_IN_SCOPES = "openid profile offline_access"


def find_agent_identity(client, cimd_url: str) -> dict | None:
    response = client.get(
        f"{GRAPH_BETA}/servicePrincipals/microsoft.graph.agentIdentity",
        params={"$filter": f"clientIdMetadataDocumentUrl eq '{cimd_url}'", "$count": "true"},
        headers={"ConsistencyLevel": "eventual"},
    )
    matches = check(response).get("value", [])
    return matches[0] if matches else None


def ensure_agent_identity(client, display_name: str, cimd_url: str, sponsor_id: str) -> dict:
    identity = find_agent_identity(client, cimd_url)
    if identity:
        print(f"  Agent identity exists: appId={identity['appId']}")
        return identity
    identity = check(
        client.post(
            f"{GRAPH_BETA}/servicePrincipals/microsoft.graph.agentIdentity",
            json={
                "displayName": display_name,
                "clientIdMetadataDocumentUrl": cimd_url,
                "sponsors@odata.bind": [f"{GRAPH_V1}/users/{sponsor_id}"],
            },
        )
    )
    print(f"  Created agent identity: appId={identity['appId']}")
    return identity


def ensure_grant(client, client_sp_id: str, resource_sp_id: str, scopes: str) -> None:
    response = client.get(
        f"{GRAPH_V1}/oauth2PermissionGrants",
        params={"$filter": f"clientId eq '{client_sp_id}' and consentType eq 'AllPrincipals'"},
    )
    existing = next((g for g in check(response).get("value", []) if g["resourceId"] == resource_sp_id), None)
    if existing is None:
        check(
            client.post(
                f"{GRAPH_V1}/oauth2PermissionGrants",
                json={
                    "clientId": client_sp_id,
                    "consentType": "AllPrincipals",
                    "resourceId": resource_sp_id,
                    "scope": scopes,
                },
            )
        )
        print(f"  Granted '{scopes}' for all users")
        return
    current = set((existing.get("scope") or "").split())
    if set(scopes.split()) <= current:
        print(f"  Already granted '{scopes}'")
        return
    merged = " ".join(sorted(current | set(scopes.split())))
    check(client.patch(f"{GRAPH_V1}/oauth2PermissionGrants/{existing['id']}", json={"scope": merged}))
    print(f"  Updated grant to '{merged}'")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("clients", nargs="*", help=f"Known client names ({', '.join(KNOWN_CLIENTS)}) or CIMD URLs")
    args = parser.parse_args()

    load_azd_env(override=True)
    client = graph_client()

    selected = args.clients or list(KNOWN_CLIENTS)
    clients = [KNOWN_CLIENTS[c] if c in KNOWN_CLIENTS else (c, c) for c in selected]

    resource_sp = check(client.get(f"{GRAPH_V1}/servicePrincipals(appId='{os.environ['ENTRA_CLIENT_ID']}')"))
    graph_sp = check(client.get(f"{GRAPH_V1}/servicePrincipals(appId='{GRAPH_APP_ID}')"))
    sponsor_id = check(client.get(f"{GRAPH_V1}/me", params={"$select": "id"}))["id"]

    for display_name, cimd_url in clients:
        print(f"{display_name} ({cimd_url})")
        identity = ensure_agent_identity(client, display_name, cimd_url, sponsor_id)
        ensure_grant(client, identity["id"], resource_sp["id"], MCP_SCOPE)
        ensure_grant(client, identity["id"], graph_sp["id"], GRAPH_SIGN_IN_SCOPES)


if __name__ == "__main__":
    main()
