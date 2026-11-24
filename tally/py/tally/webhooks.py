"""Webhooks. Events are written to an outbox in the same transaction as the change they describe;
the worker delivers them, retrying with exponential backoff."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
from datetime import datetime, timedelta

import httpx
from psycopg.types.json import Jsonb

from . import clock
from .auth import Directory
from .money import format_amount

log = logging.getLogger("tally.webhooks")

MAX_ATTEMPTS = 5
BASE_DELAY_SECONDS = 10


def enqueue(conn, directory: Directory, owners: set[str], event_type: str, data: dict, now: datetime) -> int:
    count = 0
    for owner in sorted(owners):
        url = directory.webhooks.get(owner)
        if not url:
            continue
        conn.execute(
            "INSERT INTO webhook_deliveries (owner, url, event_type, payload, next_attempt_at, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (owner, url, event_type, Jsonb({"type": event_type, "data": data}), now, now),
        )
        count += 1
    return count


def backoff(attempts: int) -> timedelta:
    """Delay before the next try after `attempts` failures: 10 s, 20 s, 40 s, 80 s."""
    return timedelta(seconds=BASE_DELAY_SECONDS * 2 ** (attempts - 1))


def signature(event_type: str, payload: dict) -> str:
    """X-Tally-Signature: partners check it over "<type>|<id>|<amount as decimal>|<currency>"."""
    data = payload.get("data", {})
    amount = format_amount(int(data["amount"]), data["currency"])
    message = f"{event_type}|{data['id']}|{amount}|{data['currency']}".encode()
    secret = os.environ.get("TALLY_WEBHOOK_SECRET", "dev-secret").encode()
    return "sha256=" + hmac.new(secret, message, hashlib.sha256).hexdigest()


def deliver_due(pool, now: datetime, timeout: float, limit: int = 50) -> dict[str, int]:
    """Try every pending delivery that is due. Returns counts of what happened."""
    counts = {"delivered": 0, "retried": 0, "failed": 0}
    with pool.connection() as conn:
        due = conn.execute(
            "SELECT id, url, event_type, payload, attempts FROM webhook_deliveries "
            "WHERE status = 'pending' AND next_attempt_at <= %s ORDER BY id LIMIT %s",
            (now, limit),
        ).fetchall()
    with httpx.Client(timeout=timeout) as http:
        for d in due:
            error = None
            try:
                r = http.post(d["url"], json=d["payload"], headers={"X-Tally-Event": d["event_type"], "X-Tally-Delivery": str(d["id"]),
                                                                    "X-Tally-Signature": signature(d["event_type"], d["payload"])})
                if r.status_code >= 300:
                    error = f"HTTP {r.status_code}"
            except httpx.HTTPError as e:
                error = f"{type(e).__name__}: {e}"
            with pool.connection() as conn:
                if error is None:
                    conn.execute(
                        "UPDATE webhook_deliveries SET status = 'delivered', attempts = attempts + 1, delivered_at = %s, last_error = NULL WHERE id = %s",
                        (clock.now(), d["id"]),
                    )
                    counts["delivered"] += 1
                    continue
                attempts = d["attempts"] + 1
                if attempts >= MAX_ATTEMPTS:
                    conn.execute(
                        "UPDATE webhook_deliveries SET status = 'failed', attempts = %s, last_error = %s WHERE id = %s",
                        (attempts, error, d["id"]),
                    )
                    counts["failed"] += 1
                    log.error("webhook %s to %s failed for good after %s attempts: %s", d["id"], d["url"], attempts, error)
                else:
                    conn.execute(
                        "UPDATE webhook_deliveries SET attempts = %s, last_error = %s, next_attempt_at = %s WHERE id = %s",
                        (attempts, error, now + backoff(attempts), d["id"]),
                    )
                    counts["retried"] += 1
                    log.warning("webhook %s to %s failed (attempt %s), retrying: %s", d["id"], d["url"], attempts, error)
    return counts
