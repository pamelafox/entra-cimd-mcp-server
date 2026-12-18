"""In-memory per-user data, keyed by the user's Entra object ID (`oid`). Resets on restart."""

from dataclasses import dataclass, field


@dataclass
class UserData:
    name: str = ""
    notes: list[str] = field(default_factory=list)
    preferences: list[str] = field(default_factory=list)


class UserStore:
    def __init__(self) -> None:
        self._users: dict[str, UserData] = {}

    def get(self, user_id: str, name: str = "") -> UserData:
        user = self._users.setdefault(user_id, UserData())
        if name:
            user.name = name
        return user

    def all_users(self) -> list[UserData]:
        return list(self._users.values())
