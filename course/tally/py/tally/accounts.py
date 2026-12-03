"""Accounts: creation, lookup, balance."""

from __future__ import annotations

import unicodedata
from datetime import datetime
from typing import Any

from . import clock, ledger
from .auth import Principal
from .errors import bad_request, forbidden, not_found
from .money import minor_units

MAX_DISPLAY_NAME = 64


def normalize_display_name(value: Any) -> str:
    """NFC-normalised, trimmed, 1 to 64 characters (code points, not bytes)."""
    if not isinstance(value, str):
        raise bad_request("invalid_display_name", "display_name must be a string")
    name = unicodedata.normalize("NFC", value).strip()
    if not 1 <= len(name) <= MAX_DISPLAY_NAME:
        raise bad_request("invalid_display_name", f"display_name must be 1 to {MAX_DISPLAY_NAME} characters")
    return name


def create_account(conn, principal: Principal, payload: dict, now: datetime) -> dict:
    currency = payload.get("currency")
    if not isinstance(currency, str):
        raise bad_request("invalid_currency", "currency is required")
    minor_units(currency)
    name = normalize_display_name(payload.get("display_name"))

    owner = payload.get("owner", principal.owner)
    overdraft = payload.get("overdraft_limit", 0)
    if isinstance(overdraft, bool) or not isinstance(overdraft, int) or overdraft < 0:
        raise bad_request("invalid_overdraft_limit", "overdraft_limit must be a non-negative whole number")
    if not principal.is_admin and (owner != principal.owner or overdraft != 0):
        raise forbidden("only an admin can open accounts for others or with an overdraft")
    if not isinstance(owner, str) or not owner:
        raise bad_request("invalid_owner", "owner must be a non-empty string")

    row = conn.execute(
        "INSERT INTO accounts (id, owner, currency, display_name, overdraft_limit, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING *",
        (ledger.new_id("acc"), owner, currency, name, overdraft, now),
    ).fetchone()
    return to_json(row)


def get_account(conn, account_id: str) -> dict:
    row = conn.execute("SELECT * FROM accounts WHERE id = %s", (account_id,)).fetchone()
    if row is None:
        raise not_found("account_not_found", f"no account {account_id}")
    return row


def to_json(row: dict) -> dict:
    return {
        "id": row["id"],
        "owner": row["owner"],
        "currency": row["currency"],
        "display_name": row["display_name"],
        "overdraft_limit": row["overdraft_limit"],
        "created_at": clock.iso(row["created_at"]),
    }
