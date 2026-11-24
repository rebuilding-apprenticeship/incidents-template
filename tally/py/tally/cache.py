"""Redis: the balance cache and the rate-limit counters."""

from __future__ import annotations

import json
import time

import redis


class BalanceCache:
    def __init__(self, client: redis.Redis, prefix: str, ttl_seconds: int):
        self.client = client
        self.prefix = prefix
        self.ttl = ttl_seconds

    def _key(self, account_id: str) -> str:
        return f"{self.prefix}balance:{account_id}"

    def get(self, account_id: str) -> int | None:
        raw = self.client.get(self._key(account_id))
        return None if raw is None else json.loads(raw)["balance"]

    def put(self, account_id: str, balance: int) -> None:
        self.client.set(self._key(account_id), json.dumps({"balance": balance}), ex=self.ttl)

    def invalidate(self, *account_ids: str) -> None:
        if account_ids:
            self.client.delete(*(self._key(a) for a in account_ids))


class RateLimiter:
    """Fixed one-minute windows, counted per owner."""

    def __init__(self, client: redis.Redis, prefix: str, per_minute: int):
        self.client = client
        self.prefix = prefix
        self.per_minute = per_minute

    def allow(self, owner: str) -> tuple[bool, int]:
        """(allowed, seconds until the window resets)."""
        now = time.time()
        window = int(now // 60)
        key = f"{self.prefix}rl:{owner}:{window}"
        pipe = self.client.pipeline()
        pipe.incr(key)
        pipe.expire(key, 120)
        count, _ = pipe.execute()
        return count <= self.per_minute, 60 - int(now % 60)
