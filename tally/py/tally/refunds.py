"""Refunds: the payee of a transfer sends some or all of it back."""

from __future__ import annotations

from datetime import datetime

from . import ledger, webhooks
from .auth import Directory, Principal, require_owner
from .errors import bad_request, not_found, unprocessable
from .money import parse_amount


def create_refund(conn, principal: Principal, payload: dict, now: datetime, directory: Directory) -> dict:
    transfer_id = payload.get("transfer_id")
    if not isinstance(transfer_id, str):
        raise bad_request("invalid_request", "transfer_id is required")
    amount = parse_amount(payload.get("amount"))
    reason = payload.get("reason")
    if reason is not None and not isinstance(reason, str):
        raise bad_request("invalid_request", "reason must be a string")

    # Lock the original so two refunds of the same transfer are applied one at a time.
    original = conn.execute(
        "SELECT * FROM transfers WHERE id = %s AND kind = 'transfer' FOR UPDATE", (transfer_id,)
    ).fetchone()
    if original is None:
        raise not_found("transfer_not_found", f"no transfer {transfer_id}")

    accounts = ledger.lock_accounts(conn, original["from_account"], original["to_account"])
    payee, payer = accounts[original["to_account"]], accounts[original["from_account"]]
    require_owner(principal, payee)

    already = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM transfers WHERE refund_of = %s", (transfer_id,)
    ).fetchone()["total"]
    if already + amount > original["amount"]:
        raise unprocessable(
            "refund_exceeds_transfer",
            f"refunds would total {already + amount}, more than the transfer's {original['amount']}",
        )
    if ledger.balance(conn, payee["id"]) - amount < -payee["overdraft_limit"]:
        raise unprocessable("insufficient_funds", "the payee account doesn't have enough money to refund")

    refund = ledger.post(
        conn, kind="refund", from_account=payee["id"], to_account=payer["id"], amount=amount,
        currency=original["currency"], created_by=principal.owner, now=now, reference=reason,
        refund_of=transfer_id,
    )
    refunded = int(already + amount)
    body = {
        "id": refund["id"],
        "transfer_id": transfer_id,
        "amount": amount,
        "currency": original["currency"],
        "reason": reason,
        "refunded_total": refunded,
        "remaining": int(original["amount"]) - refunded,
        "created_at": refund["created_at"],
    }
    webhooks.enqueue(conn, directory, {payee["owner"], payer["owner"]}, "refund.completed", body, now)
    return body
