"""Bearer tokens. Each token maps to an owner and a role ("user" or "admin").

The tokens file is JSON:
    {"tokens": {"<token>": {"owner": "alice", "role": "user"}},
     "webhooks": {"alice": "https://example.com/hooks/tally"}}
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .errors import ApiError, forbidden


@dataclass(frozen=True)
class Principal:
    owner: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class Directory:
    def __init__(self, tokens: dict[str, Principal], webhooks: dict[str, str]):
        self.tokens = tokens
        self.webhooks = webhooks

    @classmethod
    def from_file(cls, path: str) -> "Directory":
        data = json.loads(Path(path).read_text())
        tokens = {t: Principal(v["owner"], v.get("role", "user")) for t, v in data.get("tokens", {}).items()}
        return cls(tokens, dict(data.get("webhooks", {})))

    def authenticate(self, header: str | None) -> Principal:
        if not header or not header.startswith("Bearer "):
            raise ApiError(401, "unauthorized", "missing bearer token")
        principal = self.tokens.get(header[len("Bearer "):].strip())
        if principal is None:
            raise ApiError(401, "unauthorized", "unknown token")
        return principal


def require_owner(principal: Principal, account: dict) -> None:
    """Admins can act on any account. Everyone else only on their own."""
    if principal.is_admin:
        return
    if account["owner"] != principal.owner:
        raise forbidden()
