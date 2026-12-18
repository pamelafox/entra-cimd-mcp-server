import importlib
import sys

import httpx
import pytest

TENANT_ID = "00000000-0000-0000-0000-000000000001"
CLIENT_ID = "11111111-2222-3333-4444-555555555555"


def load_app(monkeypatch, base_url: str, identifier_uri: str | None):
    monkeypatch.setenv("AZURE_TENANT_ID", TENANT_ID)
    monkeypatch.setenv("ENTRA_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("MCP_SERVER_BASE_URL", base_url)
    if identifier_uri:
        monkeypatch.setenv("ENTRA_IDENTIFIER_URI", identifier_uri)
    else:
        monkeypatch.delenv("ENTRA_IDENTIFIER_URI", raising=False)
    sys.modules.pop("main", None)
    return importlib.import_module("main").app


def make_client(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.parametrize("path", ["/.well-known/oauth-protected-resource/mcp", "/.well-known/oauth-protected-resource"])
async def test_cimd_metadata(monkeypatch, path):
    app = load_app(monkeypatch, "https://mcp.example.com", "https://mcp.example.com/mcp")
    async with app.router.lifespan_context(app), make_client(app) as client:
        response = await client.get(path)
    assert response.status_code == 200
    metadata = response.json()
    assert metadata["resource"] == "https://mcp.example.com/mcp"
    assert metadata["authorization_servers"] == [f"https://login.microsoftonline.com/{TENANT_ID}/oauth21/2026-08"]
    assert metadata["scopes_supported"] == ["https://mcp.example.com/mcp/mcp.access"]


async def test_unauthenticated_challenge(monkeypatch):
    app = load_app(monkeypatch, "https://mcp.example.com", "https://mcp.example.com/mcp")
    async with app.router.lifespan_context(app), make_client(app) as client:
        response = await client.post("/mcp", json={}, headers={"Accept": "application/json, text/event-stream"})
    assert response.status_code == 401
    challenge = response.headers["www-authenticate"]
    assert 'resource_metadata="https://mcp.example.com/.well-known/oauth-protected-resource/mcp"' in challenge
    assert 'scope="https://mcp.example.com/mcp/mcp.access"' in challenge


async def test_local_dev_uses_api_identifier_uri(monkeypatch):
    app = load_app(monkeypatch, "http://localhost:8000", None)
    async with app.router.lifespan_context(app), make_client(app) as client:
        metadata = (await client.get("/.well-known/oauth-protected-resource")).json()
    assert metadata["resource"] == "http://localhost:8000/mcp"
    assert metadata["authorization_servers"] == [f"https://login.microsoftonline.com/{TENANT_ID}/oauth21/2026-08"]
    assert metadata["scopes_supported"] == [f"api://{CLIENT_ID}/mcp.access"]
