"""Prototype of a FastMCP `AzureMCPProvider`: a resource-server-only provider for Microsoft Entra ID.

This mirrors the shape of FastMCP's `Auth0MCPProvider` and `AuthKitProvider`. Entra is the authorization
server, MCP clients register with it directly (CIMD, or pre-registration for apps like VS Code), and FastMCP
only publishes protected resource metadata and validates the Entra-issued access tokens.

It exists to validate the design proposed for FastMCP. See the proposal in this repo's session notes.
"""

import logging
from urllib.parse import urlparse

from fastmcp.server.auth import RemoteAuthProvider
from fastmcp.server.auth.providers.azure import AzureJWTVerifier

logger = logging.getLogger(__name__)

# Microsoft recommends this dated profile for MCP clients and servers. Only it advertises
# client_id_metadata_document_supported, and access tokens are unchanged from v2.0.
ENTRA_PROFILE = "oauth21/2026-08"


class _BindableAzureJWTVerifier(AzureJWTVerifier):
    """AzureJWTVerifier whose Application ID URI can be set once the MCP resource URL is known."""

    def bind_identifier_uri(self, client_id: str, identifier_uri: str) -> None:
        self._identifier_uri = identifier_uri
        self.audience = [client_id, identifier_uri]


class AzureMCPProvider(RemoteAuthProvider):
    """Microsoft Entra ID resource server provider for MCP clients that use CIMD or pre-registration.

    Entra requires the Application ID URI of the server's app registration to equal the MCP endpoint
    URL (for example `https://mcp.contoso.com/mcp`), and only accepts https App ID URIs on a domain that
    is verified in the tenant. By default the provider uses the resource URL as the App ID URI.
    """

    def __init__(
        self,
        *,
        client_id: str,
        tenant_id: str,
        base_url: str,
        required_scopes: list[str],
        identifier_uri: str | None = None,
        resource_base_url: str | None = None,
        base_authority: str = "login.microsoftonline.com",
        resource_name: str | None = None,
    ) -> None:
        self._client_id = client_id
        self._explicit_identifier_uri = identifier_uri
        # Placeholder until set_mcp_path() supplies the resource URL, unless the caller set one.
        verifier = _BindableAzureJWTVerifier(
            client_id=client_id,
            tenant_id=tenant_id,
            required_scopes=required_scopes,
            identifier_uri=identifier_uri,
            base_authority=base_authority,
        )
        super().__init__(
            token_verifier=verifier,
            authorization_servers=[f"https://{base_authority}/{tenant_id}/{ENTRA_PROFILE}"],
            base_url=base_url,
            resource_base_url=resource_base_url,
            resource_name=resource_name,
        )

    @property
    def identifier_uri(self) -> str:
        return self.token_verifier._identifier_uri

    def set_mcp_path(self, mcp_path: str | None) -> None:
        super().set_mcp_path(mcp_path)
        if self._resource_url is None:
            return
        resource_url = str(self._resource_url)
        if urlparse(resource_url).path in ("", "/") or resource_url.endswith("/"):
            logger.warning(
                "MCP resource URL %s has an empty path or a trailing slash. Entra App ID URIs can't end "
                "with a slash, so CIMD clients will fail. Mount the server at a path such as /mcp.",
                resource_url,
            )
        if self._explicit_identifier_uri is None:
            self.token_verifier.bind_identifier_uri(self._client_id, resource_url)
            logger.info("Entra Application ID URI must be set to %s", resource_url)
        elif self._explicit_identifier_uri != resource_url:
            logger.warning(
                "identifier_uri %s doesn't match the MCP resource URL %s. Clients that use CIMD send the "
                "resource URL to Entra, so they won't be able to get tokens. Pre-registered clients like "
                "VS Code still work.",
                self._explicit_identifier_uri,
                resource_url,
            )
