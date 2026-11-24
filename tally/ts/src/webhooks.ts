// Webhooks. Events are written to an outbox in the same transaction as the change they describe;
// the worker delivers them, retrying with exponential backoff.

import { createHmac } from "node:crypto";

import type pg from "pg";

import * as clock from "./clock.ts";
import type { Directory } from "./auth.ts";
import type { Queryable } from "./db.ts";
import { logger } from "./log.ts";
import { formatAmount } from "./money.ts";

const log = logger("tally.webhooks");

export const MAX_ATTEMPTS = 5;
export const BASE_DELAY_SECONDS = 10;

async function enqueue(conn: Queryable, directory: Directory, owners: Set<string>, eventType: string, data: object, now: Date): Promise<number> {
  let count = 0;
  for (const owner of [...owners].sort()) {
    const url = directory.webhooks[owner];
    if (!url) continue;
    await conn.query(
      "INSERT INTO webhook_deliveries (owner, url, event_type, payload, next_attempt_at, created_at) " +
        "VALUES ($1, $2, $3, $4, $5, $6)",
      [owner, url, eventType, JSON.stringify({ type: eventType, data }), now, now],
    );
    count += 1;
  }
  return count;
}

/** Delay before the next try after `attempts` failures: 10 s, 20 s, 40 s, 80 s. Milliseconds. */
function backoff(attempts: number): number {
  return BASE_DELAY_SECONDS * 2 ** (attempts - 1) * 1000;
}

/** X-Tally-Signature: partners check it over "<type>|<id>|<amount as decimal>|<currency>". */
export function signature(eventType: string, payload: any): string {
  const data = payload?.data ?? {};
  const amount = formatAmount(Number(BigInt(data.amount)), data.currency);
  const secret = process.env.TALLY_WEBHOOK_SECRET ?? "dev-secret";
  return "sha256=" + createHmac("sha256", secret).update(`${eventType}|${data.id}|${amount}|${data.currency}`).digest("hex");
}

/** Try every pending delivery that is due. Returns counts of what happened. */
async function deliverDue(pool: pg.Pool, now: Date, timeout: number, limit = 50) {
  const counts = { delivered: 0, retried: 0, failed: 0 };
  const { rows: due } = await pool.query(
    "SELECT id, url, event_type, payload, attempts FROM webhook_deliveries " +
      "WHERE status = 'pending' AND next_attempt_at <= $1 ORDER BY id LIMIT $2",
    [now, limit],
  );
  for (const d of due) {
    const signed = signature(d.event_type, d.payload);
    let error: string | null = null;
    try {
      const r = await fetch(d.url, {
        method: "POST",
        headers: { "content-type": "application/json", "X-Tally-Event": d.event_type, "X-Tally-Delivery": String(d.id), "X-Tally-Signature": signed },
        body: JSON.stringify(d.payload),
        signal: AbortSignal.timeout(timeout * 1000),
      });
      await r.arrayBuffer();
      if (r.status >= 300) error = `HTTP ${r.status}`;
    } catch (e: any) {
      error = `${e?.name ?? "Error"}: ${e?.cause?.message ?? e?.message ?? e}`;
    }
    if (error === null) {
      await pool.query(
        "UPDATE webhook_deliveries SET status = 'delivered', attempts = attempts + 1, delivered_at = $1, last_error = NULL WHERE id = $2",
        [clock.now(), d.id],
      );
      counts.delivered += 1;
      continue;
    }
    const attempts = d.attempts + 1;
    if (attempts >= MAX_ATTEMPTS) {
      await pool.query(
        "UPDATE webhook_deliveries SET status = 'failed', attempts = $1, last_error = $2 WHERE id = $3",
        [attempts, error, d.id],
      );
      counts.failed += 1;
      log.error(`webhook ${d.id} to ${d.url} failed for good after ${attempts} attempts: ${error}`);
    } else {
      await pool.query(
        "UPDATE webhook_deliveries SET attempts = $1, last_error = $2, next_attempt_at = $3 WHERE id = $4",
        [attempts, error, new Date(now.getTime() + backoff(attempts)), d.id],
      );
      counts.retried += 1;
      log.warning(`webhook ${d.id} to ${d.url} failed (attempt ${attempts}), retrying: ${error}`);
    }
  }
  return counts;
}

// Callers go through this object, so tests can stub one operation at a time.
export const webhooks = { enqueue, backoff, deliverDue };
