"""Idempotency keys. A retried request with the same key gets the first response back.

The key row is written in the same transaction as the side effect, so either both exist or
neither does. A concurrent request with the same key waits on the row until the first commits.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime

from psycopg.types.json import Jsonb

from .errors import bad_request, unprocessable


def request_hash(path: str, payload: dict) -> str:
    canonical = json.dumps({"path": path, "body": payload}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def check_key(key: str | None) -> str | None:
    if key is None:
        return None
    if not 1 <= len(key) <= 255:
        raise bad_request("invalid_idempotency_key", "Idempotency-Key must be 1 to 255 characters")
    return key


def claim(conn, owner: str, key: str, digest: str, now: datetime) -> tuple[int, dict] | None:
    """Claim the key for this request. Returns the stored (status, body) if it was used before."""
    row = conn.execute(
        "INSERT INTO idempotency_keys (owner, key, request_hash, created_at) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (owner, key) DO NOTHING RETURNING key",
        (owner, key, digest, now),
    ).fetchone()
    if row is not None:
        return None
    stored = conn.execute(
        "SELECT request_hash, response_status, response_body FROM idempotency_keys WHERE owner = %s AND key = %s",
        (owner, key),
    ).fetchone()
    if stored["request_hash"] != digest:
        raise unprocessable("idempotency_key_reused", "this Idempotency-Key was used for a different request")
    return stored["response_status"], stored["response_body"]


def record(conn, owner: str, key: str, status: int, body: dict) -> None:
    conn.execute(
        "UPDATE idempotency_keys SET response_status = %s, response_body = %s WHERE owner = %s AND key = %s",
        (status, Jsonb(body), owner, key),
    )
