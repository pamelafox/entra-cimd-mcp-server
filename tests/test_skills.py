import pytest
from fastmcp import FastMCP
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from fastmcp.skills import SkillsClientExtension
from fastmcp.utilities.tests import asgi_server
from user_skills import UserSkillsProvider
from user_store import UserStore

ADMIN_CLAIMS = {"client_id": "demo", "sub": "admin", "oid": "admin-oid", "name": "Ada", "roles": ["Notes.Admin"]}
USER_CLAIMS = {"client_id": "demo", "sub": "user", "oid": "user-oid", "name": "Pamela (Demo)"}


@pytest.fixture
def store():
    return UserStore()


async def read_skills(store: UserStore, token: str) -> dict[str, str]:
    auth = StaticTokenVerifier(tokens={"admin-token": ADMIN_CLAIMS, "user-token": USER_CLAIMS})
    mcp = FastMCP("Test", auth=auth, providers=[UserSkillsProvider(store)])
    async with asgi_server(mcp) as server:
        async with server.client(auth=token, extensions=[SkillsClientExtension()]) as client:
            entries = await client.list_skills()
            return {
                entry.frontmatter.name: (await client.read_skill(entry.uri)).files["SKILL.md"].decode()
                for entry in entries
            }


async def test_admin_role_gates_admin_skill(store):
    user_skills = await read_skills(store, "user-token")
    admin_skills = await read_skills(store, "admin-token")

    assert sorted(user_skills) == ["my-preferences", "notes-assistant"]
    assert "Admin access" not in user_skills["notes-assistant"]
    assert sorted(admin_skills) == ["my-preferences", "notes-admin", "notes-assistant"]
    assert "use the `notes-admin` skill" in admin_skills["notes-assistant"]


async def test_skills_are_templated_with_user_data(store):
    user = store.get("user-oid", "Pamela (Demo)")
    user.notes.extend(["Buy milk", "Call Ada"])
    user.preferences.append("Use bullet points")

    skills = await read_skills(store, "user-token")

    assert "You're helping **Pamela (Demo)**" in skills["notes-assistant"]
    assert "Address them as Pamela." in skills["notes-assistant"]
    assert "They currently have 2 notes." in skills["notes-assistant"]
    assert "* Use bullet points" in skills["my-preferences"]


async def test_preferences_skill_without_preferences(store):
    skills = await read_skills(store, "user-token")

    assert "hasn't saved any preferences yet" in skills["my-preferences"]
