"""
FastMCP server secured by Microsoft Entra ID, designed for MCP clients that use
Client ID Metadata Documents (CIMD), such as Claude, Claude Code, Codex, and MCPJam.

The server is only an OAuth protected resource. AzureMCPProvider (a prototype for FastMCP)
publishes protected resource metadata pointing at Entra's CIMD-capable authorization server
and validates the Entra-issued access tokens. Clients talk to Entra directly, so there is
no OAuth proxy.

Run locally with: cd servers && uv run uvicorn main:app --host 0.0.0.0 --port 8000
"""

import logging
import os
from typing import Annotated

from azure_mcp_provider import AzureMCPProvider
from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth import require_roles
from fastmcp.server.dependencies import get_access_token
from rich.logging import RichHandler
from starlette.responses import JSONResponse
from user_skills import ADMIN_ROLE, UserSkillsProvider
from user_store import UserData, UserStore

load_dotenv(override=False)

logging.basicConfig(level=logging.INFO, format="%(message)s", handlers=[RichHandler(show_path=False)])
logger = logging.getLogger("entra_cimd_mcp")

MCP_PATH = "/mcp"
MCP_SCOPE = "mcp.access"
RESOURCE_NAME = "Entra CIMD MCP Server"

base_url = os.getenv("MCP_SERVER_BASE_URL", "http://localhost:8000").rstrip("/")
client_id = os.environ["ENTRA_CLIENT_ID"]
# When unset, the provider uses the MCP resource URL as the App ID URI, which CIMD requires.
# Locally that URL is http://localhost:8000/mcp, which can't be an App ID URI, so fall back to api://.
identifier_uri = os.getenv("ENTRA_IDENTIFIER_URI") or (
    None if base_url.startswith("https://") else f"api://{client_id}"
)
auth = AzureMCPProvider(
    client_id=client_id,
    tenant_id=os.environ["AZURE_TENANT_ID"],
    base_url=base_url,
    required_scopes=[MCP_SCOPE],
    identifier_uri=identifier_uri,
    resource_name=RESOURCE_NAME,
)

store = UserStore()
mcp = FastMCP(RESOURCE_NAME, auth=auth, providers=[UserSkillsProvider(store)])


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


@mcp.custom_route("/health", methods=["GET"])
async def health_check(_request):
    return JSONResponse({"status": "healthy"})


app = mcp.http_app(path=MCP_PATH)

# FastMCP serves protected resource metadata at /.well-known/oauth-protected-resource/mcp and advertises
# that URL in the WWW-Authenticate header, which spec-compliant MCP clients follow. Entra's docs use the
# origin root instead, so serve the same document there too.
_metadata_route = next(
    r for r in auth.get_routes(MCP_PATH) if r.path.startswith("/.well-known/oauth-protected-resource")
)
app.add_route("/.well-known/oauth-protected-resource", _metadata_route.endpoint, methods=["GET"])
