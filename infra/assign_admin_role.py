"""
Admin script: assign the Notes.Admin app role to a user, so their access tokens include it in the `roles` claim.

The user must sign in again (get a new token) before the role takes effect.

Usage:
    uv run python infra/assign_admin_role.py pamela@contoso.com
"""

import argparse
import os

from dotenv_azd import load_azd_env
from graph import GRAPH_V1, check, graph_client

ADMIN_ROLE = "Notes.Admin"


def find_user(client, user: str) -> dict:
    """Look up a user by object ID or UPN, or a guest user by their home email address."""
    response = client.get(f"{GRAPH_V1}/users/{user}", params={"$select": "id,displayName"})
    if response.status_code != 404:
        return check(response)
    matches = check(
        client.get(
            f"{GRAPH_V1}/users",
            params={"$filter": f"mail eq '{user}' or otherMails/any(m:m eq '{user}')", "$select": "id,displayName"},
            headers={"ConsistencyLevel": "eventual"},
        )
    ).get("value", [])
    if not matches:
        raise SystemExit(f"No user found for {user}")
    return matches[0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("user", help="User principal name, email address, or object ID")
    args = parser.parse_args()

    load_azd_env(override=True)
    client = graph_client()

    service_principal = check(
        client.get(
            f"{GRAPH_V1}/servicePrincipals(appId='{os.environ['ENTRA_CLIENT_ID']}')",
            params={"$select": "id,appRoles"},
        )
    )
    role = next((r for r in service_principal["appRoles"] if r["value"] == ADMIN_ROLE), None)
    if role is None:
        raise SystemExit(f"App role {ADMIN_ROLE} not found. Run: uv run python infra/auth_init.py")
    user = find_user(client, args.user)

    assignments = check(
        client.get(f"{GRAPH_V1}/servicePrincipals/{service_principal['id']}/appRoleAssignedTo", params={"$top": "999"})
    ).get("value", [])
    if any(a["principalId"] == user["id"] and a["appRoleId"] == role["id"] for a in assignments):
        print(f"{user['displayName']} already has {ADMIN_ROLE}")
        return
    check(
        client.post(
            f"{GRAPH_V1}/servicePrincipals/{service_principal['id']}/appRoleAssignedTo",
            json={"principalId": user["id"], "resourceId": service_principal["id"], "appRoleId": role["id"]},
        )
    )
    print(f"Assigned {ADMIN_ROLE} to {user['displayName']}. They need to sign in again to get the role.")


if __name__ == "__main__":
    main()
