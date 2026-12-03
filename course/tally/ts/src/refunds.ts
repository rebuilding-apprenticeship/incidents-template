// Refunds: the payee of a transfer sends some or all of it back.

import { requireOwner, type Directory, type Principal } from "./auth.ts";
import type { Queryable } from "./db.ts";
import { badRequest, notFound, unprocessable } from "./errors.ts";
import { ledger } from "./ledger.ts";
import { parseAmount } from "./money.ts";
import { webhooks } from "./webhooks.ts";

export async function createRefund(conn: Queryable, principal: Principal, payload: any, now: Date, directory: Directory) {
  const transferId = payload.transfer_id;
  if (typeof transferId !== "string") throw badRequest("invalid_request", "transfer_id is required");
  const amount = parseAmount(payload.amount);
  const reason = payload.reason ?? null;
  if (reason !== null && typeof reason !== "string") throw badRequest("invalid_request", "reason must be a string");

  // Lock the original so two refunds of the same transfer are applied one at a time.
  const original = (
    await conn.query("SELECT * FROM transfers WHERE id = $1 AND kind = 'transfer' FOR UPDATE", [transferId])
  ).rows[0];
  if (!original) throw notFound("transfer_not_found", `no transfer ${transferId}`);

  const accounts = await ledger.lockAccounts(conn, original.from_account, original.to_account);
  const payee = accounts[original.to_account];
  const payer = accounts[original.from_account];
  requireOwner(principal, payee);

  const already = Number(
    (await conn.query("SELECT COALESCE(SUM(amount), 0) AS total FROM transfers WHERE refund_of = $1", [transferId])).rows[0].total,
  );
  if (already + amount > original.amount) {
    throw unprocessable(
      "refund_exceeds_transfer",
      `refunds would total ${already + amount}, more than the transfer's ${original.amount}`,
    );
  }
  if ((await ledger.balance(conn, payee.id)) - amount < -payee.overdraft_limit) {
    throw unprocessable("insufficient_funds", "the payee account doesn't have enough money to refund");
  }

  const refund = await ledger.post(conn, {
    kind: "refund", fromAccount: payee.id, toAccount: payer.id, amount,
    currency: original.currency, createdBy: principal.owner, now, reference: reason,
    refundOf: transferId,
  });
  const refunded = already + amount;
  const body = {
    id: refund.id,
    transfer_id: transferId,
    amount,
    currency: original.currency,
    reason,
    refunded_total: refunded,
    remaining: original.amount - refunded,
    created_at: refund.created_at,
  };
  await webhooks.enqueue(conn, directory, new Set([payee.owner, payer.owner]), "refund.completed", body, now);
  return body;
}
