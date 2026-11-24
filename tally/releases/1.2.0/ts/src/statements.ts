// Statements: what happened on an account between two instants, from <= t < to.

import * as clock from "./clock.ts";
import type { Queryable } from "./db.ts";

export const PAGE_SIZE = 100;

export async function buildStatement(conn: Queryable, account: any, start: Date, end: Date) {
  const opening = Number(
    (
      await conn.query(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM ledger_entries WHERE account_id = $1 AND created_at < $2",
        [account.id, start],
      )
    ).rows[0].total,
  );
  const { rows } = await conn.query(
    `
    SELECT e.id, e.transfer_id, e.amount, e.created_at, t.kind, t.reference,
           CASE WHEN t.from_account = e.account_id THEN t.to_account ELSE t.from_account END AS counterparty
      FROM ledger_entries e
      JOIN transfers t ON t.id = e.transfer_id
     WHERE e.account_id = $1 AND e.created_at >= $2 AND e.created_at < $3
     ORDER BY e.created_at, e.id
    `,
    [account.id, start, end],
  );

  let running = opening;
  let totalIn = 0;
  let totalOut = 0;
  const entries = [];
  for (const r of rows) {
    const amount = Number(r.amount);
    running += amount;
    if (amount > 0) totalIn += amount;
    else totalOut -= amount;
    entries.push({
      id: r.id,
      transfer_id: r.transfer_id,
      kind: r.kind,
      amount,
      counterparty: r.counterparty,
      reference: r.reference,
      created_at: clock.iso(r.created_at),
      balance_after: running,
    });
  }
  const page = entries.slice(0, PAGE_SIZE);
  const nextCursor = entries.length > PAGE_SIZE ? page[PAGE_SIZE].id : null;
  return {
    account_id: account.id,
    currency: account.currency,
    from: clock.iso(start),
    to: clock.iso(end),
    opening_balance: opening,
    closing_balance: running,
    total_in: totalIn,
    total_out: totalOut,
    entries: page,
    next_cursor: nextCursor,
    generated_at: clock.iso(clock.now()),
  };
}
