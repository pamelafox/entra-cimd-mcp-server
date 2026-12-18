import logging

import pytest
from azure_mcp_provider import AzureMCPProvider

TENANT_ID = "00000000-0000-0000-0000-000000000001"
CLIENT_ID = "11111111-2222-3333-4444-555555555555"


def make_provider(**kwargs) -> AzureMCPProvider:
    return AzureMCPProvider(
        client_id=CLIENT_ID,
        tenant_id=TENANT_ID,
        base_url="https://mcp.example.com",
        required_scopes=["mcp.access"],
        **kwargs,
    )


def test_defaults_identifier_uri_to_resource_url():
    provider = make_provider()
    provider.set_mcp_path("/mcp")

    assert provider.identifier_uri == "https://mcp.example.com/mcp"
    assert provider.scopes_supported == ["https://mcp.example.com/mcp/mcp.access"]
    assert provider.token_verifier.audience == [CLIENT_ID, "https://mcp.example.com/mcp"]
    assert [str(s) for s in provider.authorization_servers] == [
        f"https://login.microsoftonline.com/{TENANT_ID}/oauth21/2026-08"
    ]


def test_warns_when_identifier_uri_does_not_match_resource_url(caplog):
    provider = make_provider(identifier_uri=f"api://{CLIENT_ID}")
    with caplog.at_level(logging.WARNING):
        provider.set_mcp_path("/mcp")

    assert provider.identifier_uri == f"api://{CLIENT_ID}"
    assert "won't be able to get tokens" in caplog.text


@pytest.mark.parametrize("mcp_path", [None, "/"])
def test_warns_when_resource_url_has_no_path(caplog, mcp_path):
    provider = make_provider()
    with caplog.at_level(logging.WARNING):
        provider.set_mcp_path(mcp_path)

    assert "empty path or a trailing slash" in caplog.text


def test_supports_sovereign_cloud_authority():
    provider = make_provider(base_authority="login.microsoftonline.us")

    assert [str(s) for s in provider.authorization_servers] == [
        f"https://login.microsoftonline.us/{TENANT_ID}/oauth21/2026-08"
    ]
