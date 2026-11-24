// The background worker: nightly statements and webhook delivery.
//
// `main.ts worker` loops forever; `main.ts worker --once [--now <instant>]` does one
// pass and prints what it did, which is how tests drive it.

import { createServer } from "node:http";

import type pg from "pg";

import * as clock from "./clock.ts";
import type { Settings } from "./config.ts";
import { logger } from "./log.ts";
import { buildStatement } from "./statements.ts";
import { webhooks } from "./webhooks.ts";

const log = logger("tally.worker");

/** The previous whole UTC day. */
export function statementPeriod(now: Date): [Date, Date] {
  const end = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  return [new Date(end.getTime() - 86_400_000), end];
}

export async function generateStatements(pool: pg.Pool, now: Date): Promise<number> {
  const [start, end] = statementPeriod(now);
  let made = 0;
  const { rows: accounts } = await pool.query(
    "SELECT a.* FROM accounts a WHERE a.created_at < $1 AND NOT EXISTS " +
      "(SELECT 1 FROM statements s WHERE s.account_id = a.id AND s.period_start = $2) ORDER BY a.id",
    [end, start],
  );
  for (const account of accounts) {
    const body = await buildStatement(pool, account, start, end);
    const { rows } = await pool.query(
      "INSERT INTO statements (account_id, period_start, period_end, body, generated_at) " +
        "VALUES ($1, $2, $3, $4, $5) ON CONFLICT DO NOTHING RETURNING account_id",
      [account.id, start, end, JSON.stringify(body), clock.now()],
    );
    made += rows.length;
  }
  return made;
}

export async function runOnce(pool: pg.Pool, settings: Settings, now?: Date) {
  now = now ?? clock.now();
  const summary = { statements: await generateStatements(pool, now) };
  return { ...summary, ...(await webhooks.deliverDue(pool, now, settings.webhookTimeoutSeconds)) };
}

const stats = { passes: 0, failures: 0, delivered: 0, retried: 0, failed: 0, lastSuccess: 0, started: Math.floor(Date.now() / 1000) };

/** GET /metrics on the worker (tally 1.1). */
function serveMetrics(port: number) {
  createServer((req, res) => {
    const s = stats;
    res.writeHead(200, { "content-type": "text/plain; version=0.0.4" });
    res.end(
      [
        "# TYPE tally_worker_passes_total counter", `tally_worker_passes_total ${s.passes}`,
        "# TYPE tally_worker_pass_failures_total counter", `tally_worker_pass_failures_total ${s.failures}`,
        "# TYPE tally_worker_deliveries_total counter",
        `tally_worker_deliveries_total{result="delivered"} ${s.delivered}`,
        `tally_worker_deliveries_total{result="retried"} ${s.retried}`,
        `tally_worker_deliveries_total{result="failed"} ${s.failed}`,
        "# TYPE tally_worker_last_success_timestamp_seconds gauge", `tally_worker_last_success_timestamp_seconds ${s.lastSuccess}`,
        "# TYPE tally_worker_start_time_seconds gauge", `tally_worker_start_time_seconds ${s.started}`,
      ].join("\n") + "\n",
    );
  }).listen(port, "0.0.0.0");
}

// Loop until stopped. tally 1.1 is crash-only: an unexpected error ends the process
// (TALLY_WORKER_EXIT_ON_ERROR, on by default) and the supervisor starts a fresh one.
export async function runForever(pool: pg.Pool, settings: Settings, interval?: number): Promise<never> {
  interval = interval ?? parseFloat(process.env.TALLY_WORKER_INTERVAL_SECONDS ?? "1");
  const exitOnError = ["1", "on", "true", "yes"].includes((process.env.TALLY_WORKER_EXIT_ON_ERROR ?? "on").toLowerCase());
  const port = parseInt(process.env.TALLY_WORKER_METRICS_PORT ?? "0", 10);
  if (port) serveMetrics(port);
  log.info(`worker started (interval ${interval}s)`);
  for (;;) {
    try {
      const summary: any = await runOnce(pool, settings);
      stats.passes += 1;
      stats.lastSuccess = Date.now() / 1000;
      stats.delivered += summary.delivered ?? 0;
      stats.retried += summary.retried ?? 0;
      stats.failed += summary.failed ?? 0;
      if (Object.values(summary).some((v) => v)) log.info(`worker pass: ${JSON.stringify(summary)}`);
    } catch (e: any) {
      stats.failures += 1;
      log.error(`worker pass failed: ${e?.stack ?? e}`);
      if (exitOnError) {
        log.error("CRITICAL worker exiting after an unexpected error; the supervisor will restart it");
        process.exit(1);
      }
    }
    await new Promise((r) => setTimeout(r, interval! * 1000));
  }
}
