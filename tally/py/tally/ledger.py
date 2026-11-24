"""Double-entry postings. Every movement of money is a transfer row plus two ledger entries."""

from __future__ import annotations

import secrets
from datetime import datetime

from . import clock


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def lock_accounts(conn, *account_ids: str) -> dict[str, dict]:
    """Lock the account rows, always in id order so two transfers can't deadlock."""
    rows = conn.execute(
        "SELECT id, owner, currency, overdraft_limit FROM accounts WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
        (sorted(set(account_ids)),),
    ).fetchall()
    return {r["id"]: r for r in rows}


def balance(conn, account_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS balance FROM ledger_entries WHERE account_id = %s", (account_id,)
    ).fetchone()
    return int(row["balance"])


def post(conn, *, kind: str, from_account: str, to_account: str, amount: int, currency: str,
         created_by: str, now: datetime, reference: str | None = None, refund_of: str | None = None) -> dict:
    transfer_id = new_id("tr" if kind == "transfer" else "rf")
    conn.execute(
        "INSERT INTO transfers (id, kind, from_account, to_account, amount, currency, reference, refund_of, created_by, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (transfer_id, kind, from_account, to_account, amount, currency, reference, refund_of, created_by, now),
    )
    conn.execute(
        "INSERT INTO ledger_entries (transfer_id, account_id, amount, created_at) VALUES (%s, %s, %s, %s), (%s, %s, %s, %s)",
        (transfer_id, from_account, -amount, now, transfer_id, to_account, amount, now),
    )
    return {
        "id": transfer_id,
        "kind": kind,
        "from_account": from_account,
        "to_account": to_account,
        "amount": amount,
        "currency": currency,
        "reference": reference,
        "created_at": clock.iso(now),
    }
