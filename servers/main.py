"""
FastMCP server secured by Microsoft Entra ID, designed for MCP clients that use
Client ID Metadata Documents (CIMD), such as Claude, Claude Code, Codex, and MCPJam.

The server is only an OAuth protected resource: it publishes protected resource
metadata pointing at Entra's CIMD-capable authorization server, and validates the
Entra-issued access tokens. Clients talk to Entra directly, so there is no OAuth proxy.

Run locally with: cd servers && uv run uvicorn main:app --host 0.0.0.0 --port 8000
"""

import logging
import os
from dataclasses import dataclass
from typing import Annotated

from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth import RemoteAuthProvider, require_roles
from fastmcp.server.auth.providers.azure import AzureJWTVerifier
from fastmcp.server.dependencies import get_access_token
from rich.logging import RichHandler
from starlette.responses import JSONResponse
from user_skills import ADMIN_ROLE, UserSkillsProvider
from user_store import UserData, UserStore

load_dotenv(override=False)

logging.basicConfig(level=logging.INFO, format="%(message)s", handlers=[RichHandler(show_path=False)])
logger = logging.getLogger("entra_cimd_mcp")

ENTRA_LOGIN_HOST = "https://login.microsoftonline.com"
# Entra only advertises CIMD support (client_id_metadata_document_supported) on this versioned endpoint.
CIMD_AUTHORIZATION_SERVER_PATH = "oauth21/2026-08"
MCP_PATH = "/mcp"
MCP_SCOPE = "mcp.access"


@dataclass(frozen=True)
class AuthSettings:
    tenant_id: str
    client_id: str
    resource_url: str
    identifier_uri: str

    @property
    def cimd_enabled(self) -> bool:
        # Entra issues CIMD tokens only when the client's `resource` matches an Application ID URI,
        # so CIMD works only when the App ID URI is the exact MCP endpoint URL.
        return self.identifier_uri == self.resource_url

    @property
    def authorization_server(self) -> str:
        if self.cimd_enabled:
            return f"{ENTRA_LOGIN_HOST}/{self.tenant_id}/{CIMD_AUTHORIZATION_SERVER_PATH}"
        return f"{ENTRA_LOGIN_HOST}/{self.tenant_id}/v2.0"

    @property
    def full_scope(self) -> str:
        return f"{self.identifier_uri}/{MCP_SCOPE}"


def load_auth_settings() -> AuthSettings:
    client_id = os.environ["ENTRA_CLIENT_ID"]
    base_url = os.getenv("MCP_SERVER_BASE_URL", "http://localhost:8000").rstrip("/")
    return AuthSettings(
        tenant_id=os.environ["AZURE_TENANT_ID"],
        client_id=client_id,
        resource_url=f"{base_url}{MCP_PATH}",
        identifier_uri=os.getenv("ENTRA_IDENTIFIER_URI") or f"api://{client_id}",
    )


def create_auth(settings: AuthSettings) -> RemoteAuthProvider:
    # Tokens from the oauth21/2026-08 endpoint are standard v2 access tokens:
    # iss = https://login.microsoftonline.com/{tid}/v2.0, aud = the app's client ID, scp = "mcp.access".
    verifier = AzureJWTVerifier(
        client_id=settings.client_id,
        tenant_id=settings.tenant_id,
        required_scopes=[MCP_SCOPE],
        identifier_uri=settings.identifier_uri,
    )
    return RemoteAuthProvider(
        token_verifier=verifier,
        authorization_servers=[settings.authorization_server],
        base_url=settings.resource_url.removesuffix(MCP_PATH),
        resource_name="Entra CIMD MCP Server",
    )


settings = load_auth_settings()
logger.info(
    "Resource %s, App ID URI %s, authorization server %s (CIMD %s)",
    settings.resource_url,
    settings.identifier_uri,
    settings.authorization_server,
    "enabled" if settings.cimd_enabled else "disabled: App ID URI doesn't match the MCP endpoint URL",
)

store = UserStore()
mcp = FastMCP("Entra CIMD MCP Server", auth=create_auth(settings), providers=[UserSkillsProvider(store)])


def _current_claims() -> dict:
    token = get_access_token()
    if token is None:
        raise ValueError("No access token found for this request")
    return token.claims


def _current_user() -> UserData:
    claims = _current_claims()
    return store.get(claims["oid"], claims.get("name", ""))


@mcp.tool
async def whoami() -> dict:
    """Return the identity of the signed-in user and the client app, as seen in the Entra access token."""
    claims = _current_claims()
    return {
        "name": claims.get("name"),
        "username": claims.get("preferred_username"),
        "user_object_id": claims.get("oid"),
        "tenant_id": claims.get("tid"),
        # For CIMD clients, this app ID is derived by Entra from the client's metadata document URL.
        "client_app_id": claims.get("azp"),
        "scopes": claims.get("scp"),
        "roles": claims.get("roles", []),
    }


@mcp.tool
async def add_note(text: Annotated[str, "The note to save"]) -> str:
    """Save a note for the signed-in user."""
    _current_user().notes.append(text)
    return "Note saved."


@mcp.tool
async def list_notes() -> list[str]:
    """List the notes saved by the signed-in user."""
    return _current_user().notes


@mcp.tool
async def add_preference(preference: Annotated[str, "A lasting preference, such as 'Use bullet points'"]) -> str:
    """Save a preference for the signed-in user. Preferences appear in their personal my-preferences skill."""
    _current_user().preferences.append(preference)
    return "Preference saved."


# Hidden from, and denied to, users whose token doesn't have the Notes.Admin app role in its `roles` claim.
@mcp.tool(auth=require_roles(ADMIN_ROLE, extract=lambda claims: claims["roles"]))
async def list_all_notes() -> list[dict]:
    """List every user's note count and most recent note. Requires the Notes.Admin role."""
    return [
        {"name": user.name, "note_count": len(user.notes), "latest_note": user.notes[-1] if user.notes else None}
        for user in store.all_users()
    ]


@mcp.custom_route("/.well-known/oauth-protected-resource", methods=["GET"])
async def root_protected_resource_metadata(_request):
    """Serve protected resource metadata at the origin root too, which Entra's docs use.

    FastMCP already serves it at /.well-known/oauth-protected-resource/mcp and advertises
    that URL in the WWW-Authenticate header, which spec-compliant MCP clients follow.
    """
    return JSONResponse(
        {
            "resource": settings.resource_url,
            "authorization_servers": [settings.authorization_server],
            "scopes_supported": [settings.full_scope],
            "bearer_methods_supported": ["header"],
            "resource_name": "Entra CIMD MCP Server",
        }
    )


@mcp.custom_route("/health", methods=["GET"])
async def health_check(_request):
    return JSONResponse({"status": "healthy"})


app = mcp.http_app(path=MCP_PATH)
