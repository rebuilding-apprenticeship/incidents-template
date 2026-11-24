// Operations support (tally 1.1): metrics, the audit trail, the FX client, request traces and
// the balance loader. Everything here is configured from the environment; see tally/README.md,
// "Operating tally".

import { appendFileSync, existsSync, statfsSync } from "node:fs";
import { dirname } from "node:path";

import pg from "pg";

import type { BalanceCache } from "./cache.ts";
import { connectionConfig, type Queryable } from "./db.ts";
import { logger } from "./log.ts";

const log = logger("tally.ops");

export const env = (name: string, fallback: string) => process.env[name] ?? fallback;
export const flag = (name: string, fallback = "off") => ["1", "on", "true", "yes"].includes(env(name, fallback).trim().toLowerCase());

export const VERSION = env("TALLY_VERSION", "1.1.0");
const STARTED = Date.now() / 1000;

// --- metrics (Prometheus text format, no dependencies) ------------------------------------------

const BUCKETS = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30];
type Labels = Record<string, string>;
type Gauge = () => [string, Labels, number][];

const key = (name: string, labels: Labels) => JSON.stringify([name, Object.entries(labels).sort()]);
const fmt = (pairs: [string, string][]) => (pairs.length ? `{${pairs.map(([k, v]) => `${k}="${v}"`).join(",")}}` : "");

class Metrics {
  counters = new Map<string, number>();
  hists = new Map<string, { counts: number[]; sum: number; n: number }>();
  help = new Map<string, [string, string]>();
  gauges: Gauge[] = [];

  describe(name: string, kind: string, text: string) {
    this.help.set(name, [kind, text]);
  }
  inc(name: string, labels: Labels = {}, value = 1) {
    const k = key(name, labels);
    this.counters.set(k, (this.counters.get(k) ?? 0) + value);
  }
  observe(name: string, labels: Labels, value: number) {
    const k = key(name, labels);
    let h = this.hists.get(k);
    if (!h) this.hists.set(k, (h = { counts: BUCKETS.map(() => 0), sum: 0, n: 0 }));
    BUCKETS.forEach((b, i) => {
      if (value <= b) h!.counts[i] += 1;
    });
    h.sum += value;
    h.n += 1;
  }
  render(): string {
    const out: string[] = [];
    const seen = new Set<string>();
    const head = (name: string) => {
      if (!seen.has(name) && this.help.has(name)) {
        const [kind, text] = this.help.get(name)!;
        out.push(`# HELP ${name} ${text}`, `# TYPE ${name} ${kind}`);
      }
      seen.add(name);
    };
    for (const [k, v] of [...this.counters].sort()) {
      const [name, pairs] = JSON.parse(k);
      head(name);
      out.push(`${name}${fmt(pairs)} ${v}`);
    }
    for (const [k, h] of [...this.hists].sort()) {
      const [name, pairs] = JSON.parse(k);
      head(name);
      BUCKETS.forEach((b, i) => out.push(`${name}_bucket${fmt([...pairs, ["le", String(b)]])} ${h.counts[i]}`));
      out.push(`${name}_bucket${fmt([...pairs, ["le", "+Inf"]])} ${h.n}`);
      out.push(`${name}_sum${fmt(pairs)} ${h.sum}`, `${name}_count${fmt(pairs)} ${h.n}`);
    }
    for (const g of this.gauges) {
      try {
        for (const [name, labels, value] of g()) {
          head(name);
          out.push(`${name}${fmt(Object.entries(labels).sort())} ${value}`);
        }
      } catch (e: any) {
        log.warning(`metrics gauge failed: ${e?.message ?? e}`);
      }
    }
    return out.join("\n") + "\n";
  }
}

export const metrics = new Metrics();
for (const [name, kind, text] of [
  ["tally_build_info", "gauge", "Version of tally running"],
  ["tally_http_requests_total", "counter", "HTTP requests by route, method and status"],
  ["tally_http_request_duration_seconds", "histogram", "HTTP request duration by route"],
  ["tally_db_pool_size", "gauge", "Connections the pool may open"],
  ["tally_db_pool_in_use", "gauge", "Connections lent out right now"],
  ["tally_db_pool_waiting", "gauge", "Requests waiting for a connection"],
  ["tally_db_pool_timeouts_total", "counter", "Requests that gave up waiting for a connection"],
  ["tally_cache_requests_total", "counter", "Balance cache lookups by result"],
  ["tally_balance_query_timeouts_total", "counter", "Balance computations cancelled by the statement timeout"],
  ["tally_fx_requests_total", "counter", "Calls to the FX provider by endpoint and outcome"],
  ["tally_audit_writes_total", "counter", "Audit records written, by result"],
  ["tally_log_volume_free_bytes", "gauge", "Free bytes on the log volume"],
  ["tally_log_volume_size_bytes", "gauge", "Size of the log volume"],
  ["tally_process_resident_memory_bytes", "gauge", "Resident memory of the process"],
  ["tally_process_cpu_seconds_total", "counter", "CPU time used by the process"],
  ["tally_process_start_time_seconds", "gauge", "When the process started (unix time)"],
  ["tally_request_traces", "gauge", "Request traces held in memory"],
]) metrics.describe(name, kind, text);

metrics.gauges.push(() => {
  const cpu = process.cpuUsage();
  const rows: [string, Labels, number][] = [
    ["tally_build_info", { version: VERSION, language: "typescript" }, 1],
    ["tally_process_resident_memory_bytes", {}, process.memoryUsage().rss],
    ["tally_process_cpu_seconds_total", {}, (cpu.user + cpu.system) / 1e6],
    ["tally_process_start_time_seconds", {}, Math.floor(STARTED)],
    ["tally_request_traces", {}, traces.items.length],
  ];
  const dir = audit.path ? dirname(audit.path) : "";
  if (dir && existsSync(dir)) {
    const st = statfsSync(dir);
    rows.push(["tally_log_volume_free_bytes", {}, st.bavail * st.bsize], ["tally_log_volume_size_bytes", {}, st.blocks * st.bsize]);
  }
  return rows;
});

// --- the API's connection pool -------------------------------------------------------------------

export class PoolTimeout extends Error {}

export function makeApiPool(url: string): pg.Pool {
  const size = parseInt(env("TALLY_DB_POOL_SIZE", "10"), 10);
  const timeoutMs = parseFloat(env("TALLY_DB_POOL_TIMEOUT_SECONDS", "5")) * 1000;
  const pool = new pg.Pool({ ...connectionConfig(url), max: size, connectionTimeoutMillis: timeoutMs, application_name: "tally-api" });
  metrics.gauges.push(() => [
    ["tally_db_pool_size", {}, size],
    ["tally_db_pool_in_use", {}, pool.totalCount - pool.idleCount],
    ["tally_db_pool_waiting", {}, pool.waitingCount],
  ]);
  return pool;
}

/** pool.connect(), turning the pool's own timeout into PoolTimeout. */
export async function connect(pool: pg.Pool): Promise<pg.PoolClient> {
  try {
    return await pool.connect();
  } catch (e: any) {
    if (String(e?.message ?? "").includes("timeout exceeded when trying to connect")) {
      metrics.inc("tally_db_pool_timeouts_total");
      throw new PoolTimeout(`no database connection within ${env("TALLY_DB_POOL_TIMEOUT_SECONDS", "5")}s (pool ${pool.totalCount}, idle ${pool.idleCount}, waiting ${pool.waitingCount})`);
    }
    throw e;
  }
}

/** Run fn on one pooled connection. */
export async function withConn<T>(pool: pg.Pool, fn: (conn: pg.PoolClient) => Promise<T>): Promise<T> {
  const conn = await connect(pool);
  try {
    return await fn(conn);
  } finally {
    conn.release();
  }
}

/** Run fn inside one transaction on one pooled connection. */
export async function transaction<T>(pool: pg.Pool, fn: (conn: pg.PoolClient) => Promise<T>): Promise<T> {
  return withConn(pool, async (conn) => {
    await conn.query("BEGIN");
    try {
      const result = await fn(conn);
      await conn.query("COMMIT");
      return result;
    } catch (e) {
      await conn.query("ROLLBACK").catch(() => {});
      throw e;
    }
  });
}

// --- audit trail ---------------------------------------------------------------------------------

// Every money movement is written to the audit trail before its transaction commits. If the
// record can't be written, the movement doesn't happen (compliance requirement FIN-7).
export const audit = {
  path: env("TALLY_AUDIT_LOG", "/var/log/tally/audit.log"),
  level: env("TALLY_AUDIT_LEVEL", "info").toLowerCase(),
  write(record: object) {
    if (!this.path) return;
    try {
      appendFileSync(this.path, JSON.stringify(record) + "\n");
      metrics.inc("tally_audit_writes_total", { result: "ok" });
    } catch (e: any) {
      metrics.inc("tally_audit_writes_total", { result: "error" });
      log.error(`audit write failed (${this.path}): ${e?.message ?? e}`);
      throw e;
    }
  },
  /** Request-level detail, only written at TALLY_AUDIT_LEVEL=trace. Never fails a request. */
  trace(record: object) {
    if (this.level !== "trace" || !this.path) return;
    try {
      appendFileSync(this.path, JSON.stringify({ trace: record }) + "\n");
    } catch {
      // ignored
    }
  },
};

// --- request traces (GET /debug/requests) --------------------------------------------------------

// Recent request traces for debugging slow requests. Each trace keeps its spans and headers.
export const traces = {
  enabled: flag("TALLY_REQUEST_TRACE_BUFFER"),
  items: [] as any[],
  byId: new Map<string, any>(),
  record(id: string, method: string, path: string, headers: object, status: number, seconds: number) {
    if (!this.enabled) return;
    const trace = {
      id, method, path, status, seconds, headers: { ...headers }, at: Date.now(),
      spans: Array.from({ length: 3 }, (_, i) => ({ name: `span-${i}`, start: Date.now(), attrs: { path, i: String(i).repeat(8) } })),
    };
    this.items.push(trace);
    this.byId.set(id, trace); // looked up by id from the debug page
  },
};

// --- FX provider client ---------------------------------------------------------------------------

export class FxUnavailable extends Error {}

export const fx = {
  url: env("TALLY_FX_URL", "http://localhost:18081").replace(/\/$/, ""),
  timeout: parseFloat(env("TALLY_FX_TIMEOUT_SECONDS", "1")),
  retries: parseInt(env("TALLY_FX_RETRIES", "3"), 10),
  breaker: flag("TALLY_FX_BREAKER"),
  failures: 0,
  openUntil: 0,
  async get(endpoint: string, params: Record<string, string | number>, timeout?: number, retries?: number): Promise<any> {
    const attempts = 1 + (retries ?? this.retries);
    const qs = new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString();
    let last = "no attempt";
    for (let attempt = 1; attempt <= attempts; attempt++) {
      if (this.breaker && Date.now() < this.openUntil) {
        metrics.inc("tally_fx_requests_total", { endpoint, outcome: "breaker_open" });
        throw new FxUnavailable("circuit open");
      }
      let outcome = "error";
      try {
        const r = await fetch(`${this.url}${endpoint}?${qs}`, { signal: AbortSignal.timeout((timeout ?? this.timeout) * 1000) });
        const body = await r.json();
        if (r.status >= 300) throw new Error(`HTTP ${r.status}`);
        metrics.inc("tally_fx_requests_total", { endpoint, outcome: "ok" });
        this.failures = 0;
        return body;
      } catch (e: any) {
        outcome = e?.name === "TimeoutError" ? "timeout" : "error";
        last = `${e?.name ?? "Error"}: ${e?.cause?.message ?? e?.message ?? e}`;
      }
      metrics.inc("tally_fx_requests_total", { endpoint, outcome });
      this.failures += 1;
      if (this.breaker && this.failures >= 5) this.openUntil = Date.now() + 10_000;
      log.warning(`fx ${endpoint} failed (attempt ${attempt} of ${attempts}): ${last}`);
    }
    throw new FxUnavailable(last);
  },
};

// --- balances: statement timeout, coalescing, warm list --------------------------------------------

const BALANCE_TIMEOUT_MS = parseInt(env("TALLY_BALANCE_QUERY_TIMEOUT_MS", "2000"), 10);
const COALESCE = flag("TALLY_CACHE_COALESCE");
const recentMisses: string[] = [];
const inflight = new Map<string, Promise<number>>();

export class BalanceTimeout extends Error {}

export async function computeBalance(conn: Queryable, accountId: string, timeoutMs = BALANCE_TIMEOUT_MS): Promise<number> {
  try {
    await conn.query("BEGIN");
    await conn.query("SELECT set_config('statement_timeout', $1, true)", [String(timeoutMs)]);
    const { rows } = await conn.query("SELECT COALESCE(SUM(amount), 0) AS balance FROM ledger_entries WHERE account_id = $1", [accountId]);
    await conn.query("COMMIT");
    return Number(rows[0].balance);
  } catch (e: any) {
    await conn.query("ROLLBACK").catch(() => {});
    if (e?.code === "57014") {
      metrics.inc("tally_balance_query_timeouts_total");
      log.warning(`balance for ${accountId} cancelled after ${timeoutMs} ms (statement timeout)`);
      throw new BalanceTimeout(accountId);
    }
    throw e;
  }
}

/** The balance from the cache, or computed and cached. */
export async function loadBalance(pool: pg.Pool, cache: BalanceCache, accountId: string): Promise<number> {
  const cached = await cache.get(accountId);
  if (cached !== null) {
    metrics.inc("tally_cache_requests_total", { result: "hit" });
    return cached;
  }
  metrics.inc("tally_cache_requests_total", { result: "miss" });
  recentMisses.push(accountId);
  if (recentMisses.length > 200) recentMisses.shift();
  const compute = () =>
    withConn(pool, async (conn) => {
      const balance = await computeBalance(conn, accountId);
      await cache.put(accountId, balance);
      return balance;
    });
  if (!COALESCE) return compute();
  let p = inflight.get(accountId);
  if (!p) {
    p = compute().finally(() => inflight.delete(accountId));
    inflight.set(accountId, p);
  }
  return p;
}

/** Recompute the balances that recently missed the cache, one at a time, without a timeout. */
export async function warm(pool: pg.Pool, cache: BalanceCache): Promise<number> {
  const ids = [...new Set([...recentMisses].reverse())];
  for (const id of ids) {
    await withConn(pool, async (conn) => cache.put(id, await computeBalance(conn, id, 0)));
  }
  return ids.length;
}

export const utcnow = () => new Date().toISOString();
