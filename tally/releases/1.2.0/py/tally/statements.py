"""Statements: what happened on an account between two instants, from <= t < to."""

from __future__ import annotations

from datetime import datetime

from . import clock

PAGE_SIZE = 100


def build_statement(conn, account: dict, start: datetime, end: datetime) -> dict:
    opening = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM ledger_entries WHERE account_id = %s AND created_at < %s",
        (account["id"], start),
    ).fetchone()["total"]
    rows = conn.execute(
        """
        SELECT e.id, e.transfer_id, e.amount, e.created_at, t.kind, t.reference,
               CASE WHEN t.from_account = e.account_id THEN t.to_account ELSE t.from_account END AS counterparty
          FROM ledger_entries e
          JOIN transfers t ON t.id = e.transfer_id
         WHERE e.account_id = %s AND e.created_at >= %s AND e.created_at < %s
         ORDER BY e.created_at, e.id
        """,
        (account["id"], start, end),
    ).fetchall()

    running = int(opening)
    entries, total_in, total_out = [], 0, 0
    for r in rows:
        amount = int(r["amount"])
        running += amount
        if amount > 0:
            total_in += amount
        else:
            total_out -= amount
        entries.append({
            "id": r["id"],
            "transfer_id": r["transfer_id"],
            "kind": r["kind"],
            "amount": amount,
            "counterparty": r["counterparty"],
            "reference": r["reference"],
            "created_at": clock.iso(r["created_at"]),
            "balance_after": running,
        })
    page = entries[:PAGE_SIZE]
    next_cursor = page[PAGE_SIZE]["id"] if len(entries) > PAGE_SIZE else None
    return {
        "account_id": account["id"],
        "currency": account["currency"],
        "from": clock.iso(start),
        "to": clock.iso(end),
        "opening_balance": int(opening),
        "closing_balance": running,
        "total_in": total_in,
        "total_out": total_out,
        "entries": page,
        "next_cursor": next_cursor,
        "generated_at": clock.iso(clock.now()),
    }
