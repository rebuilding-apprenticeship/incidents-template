// Transfers between two accounts in the same currency.

import { requireOwner, type Directory, type Principal } from "./auth.ts";
import type { Queryable } from "./db.ts";
import { badRequest, notFound, unprocessable } from "./errors.ts";
import { ledger } from "./ledger.ts";
import { parseAmount } from "./money.ts";
import { webhooks } from "./webhooks.ts";

export const MAX_REFERENCE = 140;

export async function createTransfer(conn: Queryable, principal: Principal, payload: any, now: Date, directory: Directory) {
  const fromId = payload.from_account;
  const toId = payload.to_account;
  if (typeof fromId !== "string" || typeof toId !== "string") {
    throw badRequest("invalid_request", "from_account and to_account are required");
  }
  if (fromId === toId) throw badRequest("same_account", "from_account and to_account must differ");
  const amount = parseAmount(payload.amount);
  const reference = payload.reference ?? null;
  if (reference !== null && (typeof reference !== "string" || [...reference].length > MAX_REFERENCE)) {
    throw badRequest("invalid_reference", `reference must be a string of at most ${MAX_REFERENCE} characters`);
  }

  const accounts = await ledger.lockAccounts(conn, fromId, toId);
  const source = accounts[fromId];
  const dest = accounts[toId];
  if (!source) throw notFound("account_not_found", `no account ${fromId}`);
  requireOwner(principal, source);
  if (!dest) throw notFound("account_not_found", `no account ${toId}`);
  const currency = "currency" in payload ? payload.currency : source.currency;
  if (source.currency !== dest.currency || currency !== source.currency) {
    throw badRequest("currency_mismatch", "both accounts and the transfer must use the same currency");
  }

  if ((await ledger.balance(conn, fromId)) - amount < -source.overdraft_limit) {
    throw unprocessable("insufficient_funds", "the source account doesn't have enough money");
  }

  const transfer = await ledger.post(conn, {
    kind: "transfer", fromAccount: fromId, toAccount: toId, amount,
    currency: source.currency, createdBy: principal.owner, now, reference,
  });
  await webhooks.enqueue(conn, directory, new Set([source.owner, dest.owner]), "transfer.completed", transfer, now);
  return transfer;
}
