"""
Pre-provision script: create or update the Entra app registration for the MCP server.

- Exposes the delegated scope `mcp.access` (v2 access tokens).
- Pre-authorizes VS Code, which doesn't use CIMD.
- Sets the Application ID URIs: api://{client_id}, plus https://{MCP_CUSTOM_DOMAIN}/mcp when a custom
  domain is configured. CIMD only works when the App ID URI exactly equals the MCP endpoint URL, and
  Entra only accepts https App ID URIs on a domain that is verified in the tenant.
- Ensures the app has a service principal, so admins can grant CIMD clients access to it.

Safe to re-run: it only patches what is missing.
"""

import os
import uuid

from dotenv_azd import load_azd_env
from graph import GRAPH_V1, MCP_SCOPE, check, graph_client, update_azd_env

APP_DISPLAY_NAME = "Entra CIMD MCP Server"
VSCODE_CLIENT_ID = "aebc6443-996d-45c2-90f0-388ff96faa56"
ADMIN_ROLE = "Notes.Admin"


def scope_definition() -> dict:
    return {
        "id": str(uuid.uuid4()),
        "value": MCP_SCOPE,
        "type": "User",
        "isEnabled": True,
        "adminConsentDisplayName": "Access the MCP server",
        "adminConsentDescription": "Allows the app to call the MCP server as the signed-in user.",
        "userConsentDisplayName": "Access the MCP server",
        "userConsentDescription": "Allow the app to call the MCP server on your behalf.",
    }


def get_or_create_app(client, client_id: str | None) -> dict:
    if client_id:
        response = client.get(f"{GRAPH_V1}/applications(appId='{client_id}')")
        if response.status_code != 404:
            app = check(response)
            print(f"Using existing app registration {client_id}")
            return app
        print(f"App registration {client_id} not found, creating a new one.")
    app = check(
        client.post(
            f"{GRAPH_V1}/applications",
            json={
                "displayName": APP_DISPLAY_NAME,
                "signInAudience": "AzureADMyOrg",
                "api": {"requestedAccessTokenVersion": 2, "oauth2PermissionScopes": [scope_definition()]},
            },
        )
    )
    print(f"Created app registration {app['appId']}")
    return app


def ensure_api(client, app: dict) -> str:
    """Ensure the mcp.access scope, v2 tokens, and VS Code pre-authorization. Returns the scope ID."""
    api = app.get("api") or {}
    scopes = api.get("oauth2PermissionScopes") or []
    scope = next((s for s in scopes if s["value"] == MCP_SCOPE), None)
    if scope is None:
        scope = scope_definition()
        scopes = [*scopes, scope]
        check(client.patch(f"{GRAPH_V1}/applications/{app['id']}", json={"api": {"oauth2PermissionScopes": scopes}}))
        print(f"Added scope {MCP_SCOPE}")

    pre_authorized = api.get("preAuthorizedApplications") or []
    needs_update = api.get("requestedAccessTokenVersion") != 2 or not any(
        p["appId"] == VSCODE_CLIENT_ID and scope["id"] in p["delegatedPermissionIds"] for p in pre_authorized
    )
    if needs_update:
        pre_authorized = [p for p in pre_authorized if p["appId"] != VSCODE_CLIENT_ID]
        pre_authorized.append({"appId": VSCODE_CLIENT_ID, "delegatedPermissionIds": [scope["id"]]})
        check(
            client.patch(
                f"{GRAPH_V1}/applications/{app['id']}",
                json={"api": {"requestedAccessTokenVersion": 2, "preAuthorizedApplications": pre_authorized}},
            )
        )
        print("Set v2 access tokens and pre-authorized VS Code")
    return scope["id"]


def ensure_admin_role(client, app: dict) -> None:
    """Define the Notes.Admin app role. Assigned users get it in their access token's `roles` claim."""
    roles = app.get("appRoles") or []
    if any(role["value"] == ADMIN_ROLE for role in roles):
        return
    role = {
        "id": str(uuid.uuid4()),
        "value": ADMIN_ROLE,
        "displayName": "Notes admin",
        "description": "Can view notes across all users and use the notes-admin skill.",
        "allowedMemberTypes": ["User"],
        "isEnabled": True,
    }
    check(client.patch(f"{GRAPH_V1}/applications/{app['id']}", json={"appRoles": [*roles, role]}))
    print(f"Added app role {ADMIN_ROLE}")


def ensure_identifier_uris(client, app: dict, custom_domain: str | None) -> None:
    default_uri = f"api://{app['appId']}"
    wanted = [default_uri]
    if custom_domain:
        wanted.insert(0, f"https://{custom_domain}/mcp")
    current = app.get("identifierUris") or []
    if all(uri in current for uri in wanted):
        print(f"Application ID URIs already set: {', '.join(current)}")
        return
    response = client.patch(
        f"{GRAPH_V1}/applications/{app['id']}", json={"identifierUris": sorted(set(current) | set(wanted))}
    )
    if response.status_code == 400 and "HostNameNotOnVerifiedDomain" in response.text:
        parent = custom_domain.split(".", 1)[1] if custom_domain and custom_domain.count(".") > 1 else custom_domain
        print(
            f"\nWARNING: Entra rejected https://{custom_domain}/mcp because the domain isn't verified in this tenant.\n"
            f"Verify '{parent}' under Entra ID > Domain names, then run: uv run python infra/auth_init.py\n"
            "CIMD clients won't work until then. Continuing with api:// only.\n"
        )
        if default_uri not in current:
            body = {"identifierUris": [*current, default_uri]}
            check(client.patch(f"{GRAPH_V1}/applications/{app['id']}", json=body))
        return
    check(response)
    print(f"Set Application ID URIs: {', '.join(wanted)}")


def ensure_service_principal(client, app_id: str) -> None:
    response = client.get(f"{GRAPH_V1}/servicePrincipals(appId='{app_id}')")
    if response.status_code == 404:
        check(client.post(f"{GRAPH_V1}/servicePrincipals", json={"appId": app_id}))
        print("Created service principal")
    else:
        check(response)


def main() -> None:
    load_azd_env(override=True)
    client = graph_client()
    app = get_or_create_app(client, os.getenv("ENTRA_CLIENT_ID"))
    ensure_api(client, app)
    ensure_admin_role(client, app)
    ensure_identifier_uris(client, app, os.getenv("MCP_CUSTOM_DOMAIN"))
    ensure_service_principal(client, app["appId"])
    if os.getenv("ENTRA_CLIENT_ID") != app["appId"]:
        update_azd_env("ENTRA_CLIENT_ID", app["appId"])
        print(f"Saved ENTRA_CLIENT_ID={app['appId']}")


if __name__ == "__main__":
    main()
