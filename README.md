# Entra CIMD MCP server (proof of concept)

A minimal [FastMCP](https://gofastmcp.com) server secured by Microsoft Entra ID, intended to work with MCP clients that register themselves using [Client ID Metadata Documents (CIMD)](https://learn.microsoft.com/entra/agent-id/client-id-metadata-documents), such as Claude, Claude Code, Codex, and MCPJam.

> [!IMPORTANT]
> CIMD support in Microsoft Entra ID is in public preview. This repo is a proof of concept, not a production template.

## How it works

The server is only an OAuth protected resource. MCP clients sign in with Entra directly, using their CIMD URL as the `client_id`:

1. The client calls `/mcp` without a token and gets a `401` whose `WWW-Authenticate` header points to the protected resource metadata.
2. The metadata says the resource is `https://mcp.pamelafox.org/mcp` and the authorization server is `https://login.microsoftonline.com/{tenant}/oauth21/2026-08`. Entra only advertises `client_id_metadata_document_supported: true` on this versioned endpoint, not on `/v2.0`.
3. The client sends the user to Entra with `client_id=<its CIMD URL>`, `resource=https://mcp.pamelafox.org/mcp`, and `scope=https://mcp.pamelafox.org/mcp/mcp.access`.
4. Entra fetches and validates the CIMD document, maps the client to an agent identity in the tenant, checks consent, and issues a v2 access token (`aud` = the server's client ID, `scp` = `mcp.access`).
5. The server validates the token with FastMCP's `AzureJWTVerifier`.

Two Entra requirements drive the setup:

* **The Application ID URI must equal the MCP endpoint URL** (`https://mcp.pamelafox.org/mcp`), because clients send that URL as `resource`.
* **Entra only accepts `https://` Application ID URIs on a domain that's verified in the tenant**, so the server needs a custom domain. The default `*.azurecontainerapps.io` host can't be used for CIMD.

When the App ID URI doesn't match the endpoint URL (local development, or before the custom domain is bound), the server falls back to the regular `/v2.0` authority with `api://{client_id}` scopes, which works for VS Code but not for CIMD clients.

## What's in the repo

| Path | Purpose |
|---|---|
| [servers/main.py](servers/main.py) | FastMCP server with `whoami`, notes, and preferences tools |
| [infra/auth_init.py](infra/auth_init.py) | `azd` preprovision hook: creates/updates the Entra app registration, `mcp.access` scope, App ID URIs, and VS Code pre-authorization |
| [infra/verify_domain.py](infra/verify_domain.py) | Admin script: adds the parent domain to the Entra tenant and verifies it, so it can be used in an `https://` App ID URI |
| [infra/bind_custom_domain.sh](infra/bind_custom_domain.sh) | Binds the custom domain and a free managed certificate to the Container App |
| [infra/add_cimd_clients.py](infra/add_cimd_clients.py) | Admin script: pre-approves CIMD clients and grants them `mcp.access` for all users |
| [infra/main.bicep](infra/main.bicep) | Azure Container Apps, Basic container registry, and Log Analytics |

## Entra-gated skills

The server also serves [skills over MCP](https://gofastmcp.com/docs/servers/skills), personalized for each signed-in user. [servers/user_skills.py](servers/user_skills.py) renders the Jinja templates in [servers/skill_templates/](servers/skill_templates) with claims from the user's Entra access token and their saved data:

| Skill | Who sees it | Personalized with |
|---|---|---|
| `notes-assistant` | Everyone | The user's name, username, and note count. Users with `Notes.Admin` also see an "Admin access" section. |
| `my-preferences` | Everyone | The preferences the user saved with the `add_preference` tool |
| `notes-admin` | Only users with the `Notes.Admin` app role | The user's name. Pairs with the `list_all_notes` tool, which is also restricted to `Notes.Admin`. |

`Notes.Admin` is an Entra app role defined by [infra/auth_init.py](infra/auth_init.py). Entra includes assigned app roles in the access token's `roles` claim, so the server needs no Microsoft Graph calls. To assign the role:

```shell
uv run python infra/assign_admin_role.py user@contoso.com
```

The user must sign in again to get a token with the new role. Notes and preferences are stored in memory and reset when the server restarts.

## Setup

### Prerequisites

* [Azure Developer CLI](https://aka.ms/azd), [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli), and [uv](https://docs.astral.sh/uv/)
* An Entra tenant where you're a **Global Administrator** (or Domain Name Administrator, Cloud Application Administrator, and Agent ID Administrator), and an Azure subscription in it
* A domain you control, whose DNS you can edit

### 1. Sign in and create an environment

```shell
azd auth login --tenant-id <tenant-id>
az login --tenant <tenant-id>
azd env new <env-name>
azd env set AZURE_TENANT_ID <tenant-id>
```

### 2. Verify the parent domain in Entra

Add the parent domain (for example `pamelafox.org`) to the tenant:

```shell
uv run python infra/verify_domain.py pamelafox.org
```

The script prints an `MS=...` TXT record. Create it at the root of the domain at your DNS provider, then run the same command again to verify the domain.

You can also do this in the [Entra admin center](https://entra.microsoft.com) under **Entra ID > Domain names > Add custom domain**. If that button is unavailable, check that you're signed in to the portal with an account that has the Global Administrator or Domain Name Administrator role in this tenant.

### 3. Deploy

```shell
azd up
```

This creates the app registration (`ENTRA_CLIENT_ID`) and deploys the server on its default Container Apps hostname.

### 4. Bind the custom domain

Get the DNS values:

```shell
azd env get-value SERVICE_SERVER_HOSTNAME
azd env get-value SERVICE_SERVER_DOMAIN_VERIFICATION_ID
```

At your DNS provider, create:

| Type | Name | Value |
|---|---|---|
| CNAME | `mcp` | the `SERVICE_SERVER_HOSTNAME` value |
| TXT | `asuid.mcp` | the `SERVICE_SERVER_DOMAIN_VERIFICATION_ID` value |

Then bind the domain and redeploy, which adds the `https://mcp.pamelafox.org/mcp` App ID URI and switches the server to the CIMD authority:

```shell
./infra/bind_custom_domain.sh mcp.pamelafox.org
azd up
```

Check the result:

```shell
curl https://mcp.pamelafox.org/.well-known/oauth-protected-resource/mcp
curl -i -X POST https://mcp.pamelafox.org/mcp
```

The metadata should show the `oauth21/2026-08` authorization server, and the `401` should include `resource_metadata` and `scope`.

### 5. Approve CIMD clients

Under Entra's default consent policy, users can't consent to custom scopes like `mcp.access` for CIMD clients. Pre-approve the clients as an admin:

```shell
uv run python infra/add_cimd_clients.py                 # Claude, Claude Code, Codex, MCPJam
uv run python infra/add_cimd_clients.py claude mcpjam   # or a subset
```

To do it in the portal instead: **Entra ID > Agents > Agent identities > Add agent identity**, enter the CIMD URL, then grant admin consent for `mcp.access`.

### 6. Connect a client

Add `https://mcp.pamelafox.org/mcp` as a remote MCP server in the client, then ask it to call `whoami`. Test with a non-admin user to see what regular users experience. The `client_app_id` in the response is the app ID that Entra derived from the client's CIMD URL.

## Client compatibility

| Client | CIMD URL | Status |
|---|---|---|
| Claude Desktop / claude.ai | `https://claude.ai/oauth/mcp-oauth-client-metadata` | ✅ Tested in Claude Desktop: works (choose "Claude's OAuth client (CIMD)" when adding the connector) |
| Claude Code CLI | `https://claude.ai/oauth/claude-code-client-metadata` | ❌ Tested in the CLI: `AADSTS10051012` (see below) |
| Codex CLI | `https://chatgpt.com/oauth/codex/client.json` | ❌ Tested in the CLI (`codex mcp add`/`login`): `AADSTS10051012` (see below) |
| MCPJam | `https://www.mcpjam.com/.well-known/oauth/client-metadata.json` | ❌ Tested in MCPJam Inspector: `AADSTS10051012` (see below) |
| ChatGPT | `https://chatgpt.com/oauth/client.json` | Not supported: uses `private_key_jwt`, which the preview doesn't support |
| VS Code | n/a (first-party app `aebc6443-996d-45c2-90f0-388ff96faa56`) | ✅ Tested: works. VS Code doesn't use CIMD; it signs in as its pre-authorized first-party app, and the server accepts its token alongside CIMD clients. |

### Claude Desktop walkthrough

Adding the server as a custom connector, with **Claude's OAuth client (CIMD)** selected:

![Add custom connector dialog with Claude's OAuth client (CIMD) selected](docs/images/claude-add-connector-cimd.png)

After signing in to Entra, the connector shows as connected:

![Connected custom connector with the add_note, list_notes, and whoami tools](docs/images/claude-connector-connected.png)

Calling `whoami` as a non-admin user. The `client_app_id` is the agent identity that Entra derived from Claude's CIMD URL:

![whoami output in Claude Desktop](docs/images/claude-whoami.png)

### Known issue: `application_type` is rejected

As of December 2026, Entra rejects any client metadata document that contains `application_type`, before the user signs in:

```text
AADSTS10051012: The Client ID Metadata Document contains unsupported security-sensitive metadata 'application_type'.
```

The Claude Code CLI, Codex CLI, and MCPJam documents all declare `"application_type": "native"`. All three failed when tested. The Claude web/desktop document omits the field and works. The rejection happens at Entra's `/authorize` endpoint, so the MCP server can't work around it. Microsoft's docs list Claude Code and Codex as supported, so this is likely a preview limitation or regression.

## Local development

```shell
uv sync
cd servers && uv run uvicorn main:app --reload --port 8000
```

`azd provision` writes `.env` with `AZURE_TENANT_ID` and `ENTRA_CLIENT_ID`. Locally, the resource URL is `http://localhost:8000/mcp`, so CIMD is disabled and only VS Code can connect.

Run the checks:

```shell
uv run ruff check . && uv run pytest
```

## Costs

The Container App keeps one replica warm (`minReplicas: 1`), because cold starts can time out MCP clients during OAuth discovery. Idle replicas are billed at a reduced rate, so expect roughly $10–15/month plus about $5/month for the Basic container registry. Run `azd down --purge` when you're done.

## References

* [Client ID Metadata Documents in Microsoft Entra ID](https://learn.microsoft.com/entra/agent-id/client-id-metadata-documents)
* [Configure a client to use a CIMD](https://learn.microsoft.com/entra/agent-id/configure-client-id-metadata-document)
* [Secure an MCP server with Microsoft Entra ID](https://learn.microsoft.com/entra/agent-id/secure-mcp-server-with-entra-id)
* [Manage CIMD clients](https://learn.microsoft.com/entra/agent-id/manage-client-id-metadata-document-clients)
* [MCP authorization specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)
