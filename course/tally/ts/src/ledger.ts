// Double-entry postings. Every movement of money is a transfer row plus two ledger entries.

import { randomBytes } from "node:crypto";

import * as clock from "./clock.ts";
import type { Queryable } from "./db.ts";

export type Transfer = {
  id: string;
  kind: string;
  from_account: string;
  to_account: string;
  amount: number;
  currency: string;
  reference: string | null;
  created_at: string;
};

function newId(prefix: string): string {
  return `${prefix}_${randomBytes(8).toString("hex")}`;
}

/** Lock the account rows, always in id order so two transfers can't deadlock. */
async function lockAccounts(conn: Queryable, ...accountIds: string[]): Promise<Record<string, any>> {
  const { rows } = await conn.query(
    "SELECT id, owner, currency, overdraft_limit FROM accounts WHERE id = ANY($1) ORDER BY id FOR UPDATE",
    [[...new Set(accountIds)].sort()],
  );
  return Object.fromEntries(rows.map((r) => [r.id, r]));
}

async function balance(conn: Queryable, accountId: string): Promise<number> {
  const { rows } = await conn.query(
    "SELECT COALESCE(SUM(amount), 0) AS balance FROM ledger_entries WHERE account_id = $1",
    [accountId],
  );
  return Number(rows[0].balance);
}

type Posting = {
  kind: string;
  fromAccount: string;
  toAccount: string;
  amount: number;
  currency: string;
  createdBy: string;
  now: Date;
  reference?: string | null;
  refundOf?: string | null;
};

async function post(conn: Queryable, p: Posting): Promise<Transfer> {
  const transferId = newId(p.kind === "transfer" ? "tr" : "rf");
  const reference = p.reference ?? null;
  await conn.query(
    "INSERT INTO transfers (id, kind, from_account, to_account, amount, currency, reference, refund_of, created_by, created_at) " +
      "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)",
    [transferId, p.kind, p.fromAccount, p.toAccount, p.amount, p.currency, reference, p.refundOf ?? null, p.createdBy, p.now],
  );
  await conn.query(
    "INSERT INTO ledger_entries (transfer_id, account_id, amount, created_at) VALUES ($1, $2, $3, $4), ($5, $6, $7, $8)",
    [transferId, p.fromAccount, -p.amount, p.now, transferId, p.toAccount, p.amount, p.now],
  );
  return {
    id: transferId,
    kind: p.kind,
    from_account: p.fromAccount,
    to_account: p.toAccount,
    amount: p.amount,
    currency: p.currency,
    reference,
    created_at: clock.iso(p.now),
  };
}

// Callers go through this object, so tests can stub one operation at a time.
export const ledger = { newId, lockAccounts, balance, post };
