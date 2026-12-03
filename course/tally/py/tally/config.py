"""Settings, read from the environment when the app or worker starts."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    redis_prefix: str
    tokens_file: str
    rate_limit_per_minute: int
    balance_ttl_seconds: int
    webhook_timeout_seconds: float


def load() -> Settings:
    env = os.environ
    return Settings(
        database_url=env.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/tally"),
        redis_url=env.get("REDIS_URL", "redis://localhost:6379/0"),
        redis_prefix=env.get("TALLY_REDIS_PREFIX", "tally:"),
        tokens_file=env.get("TALLY_TOKENS_FILE", "tokens.json"),
        rate_limit_per_minute=int(env.get("TALLY_RATE_LIMIT_PER_MINUTE", "600")),
        balance_ttl_seconds=int(env.get("TALLY_BALANCE_TTL_SECONDS", "30")),
        webhook_timeout_seconds=float(env.get("TALLY_WEBHOOK_TIMEOUT_SECONDS", "5")),
    )
