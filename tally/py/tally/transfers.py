"""Transfers between two accounts in the same currency."""

from __future__ import annotations

from datetime import datetime

from . import ledger, webhooks
from .auth import Directory, Principal, require_owner
from .errors import bad_request, not_found, unprocessable
from .money import parse_amount

MAX_REFERENCE = 140


def create_transfer(conn, principal: Principal, payload: dict, now: datetime, directory: Directory) -> dict:
    from_id, to_id = payload.get("from_account"), payload.get("to_account")
    if not isinstance(from_id, str) or not isinstance(to_id, str):
        raise bad_request("invalid_request", "from_account and to_account are required")
    if from_id == to_id:
        raise bad_request("same_account", "from_account and to_account must differ")
    amount = parse_amount(payload.get("amount"))
    reference = payload.get("reference")
    if reference is not None and (not isinstance(reference, str) or len(reference) > MAX_REFERENCE):
        raise bad_request("invalid_reference", f"reference must be a string of at most {MAX_REFERENCE} characters")

    accounts = ledger.lock_accounts(conn, from_id, to_id)
    source, dest = accounts.get(from_id), accounts.get(to_id)
    if source is None:
        raise not_found("account_not_found", f"no account {from_id}")
    require_owner(principal, source)
    if dest is None:
        raise not_found("account_not_found", f"no account {to_id}")
    if source["currency"] != dest["currency"] or payload.get("currency", source["currency"]) != source["currency"]:
        raise bad_request("currency_mismatch", "both accounts and the transfer must use the same currency")

    if ledger.balance(conn, from_id) - amount < -source["overdraft_limit"]:
        raise unprocessable("insufficient_funds", "the source account doesn't have enough money")

    transfer = ledger.post(
        conn, kind="transfer", from_account=from_id, to_account=to_id, amount=amount,
        currency=source["currency"], created_by=principal.owner, now=now, reference=reference,
    )
    webhooks.enqueue(conn, directory, {source["owner"], dest["owner"]}, "transfer.completed", transfer, now)
    return transfer
