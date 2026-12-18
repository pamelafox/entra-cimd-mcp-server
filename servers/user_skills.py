"""Skills that are personalized for the signed-in user, based on their Entra access token claims and saved data."""

from pathlib import Path

from fastmcp import Skill
from fastmcp.server.dependencies import get_access_token
from fastmcp.skills.provider import SkillCatalogProvider
from jinja2 import Environment, FileSystemLoader
from user_store import UserStore

ADMIN_ROLE = "Notes.Admin"
TEMPLATES_DIR = Path(__file__).parent / "skill_templates"

templates = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=False,
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
)


def has_admin_role(claims: dict) -> bool:
    return ADMIN_ROLE in claims.get("roles", [])


def build_skills(claims: dict, store: UserStore) -> list[Skill]:
    name = claims.get("name") or claims.get("preferred_username") or "there"
    user = store.get(claims["oid"], name)
    context = {
        "name": name,
        "first_name": name.split()[0],
        "username": claims.get("preferred_username", ""),
        "is_admin": has_admin_role(claims),
        "note_count": len(user.notes),
        "preferences": user.preferences,
    }
    skill_names = ["notes-assistant", "my-preferences"]
    # Gated by an Entra app role: users without Notes.Admin never discover this skill.
    if context["is_admin"]:
        skill_names.append("notes-admin")
    return [
        Skill.from_files({"SKILL.md": templates.get_template(f"{skill_name}/SKILL.md").render(context)})
        for skill_name in skill_names
    ]


class UserSkillsProvider(SkillCatalogProvider):
    """Renders the skill templates for whoever is calling. FastMCP calls load_skills() once per MCP request."""

    def __init__(self, store: UserStore) -> None:
        super().__init__()
        self._store = store

    async def load_skills(self) -> list[Skill]:
        token = get_access_token()
        if token is None or "oid" not in token.claims:
            return []
        return build_skills(token.claims, self._store)
