// The HTTP API.

import { randomBytes } from "node:crypto";

import Fastify, { type FastifyInstance, type FastifyReply, type FastifyRequest } from "fastify";
import { Redis } from "ioredis";
import type pg from "pg";

import * as accounts from "./accounts.ts";
import { Directory, isAdmin, requireOwner, type Principal } from "./auth.ts";
import { BalanceCache, RateLimiter } from "./cache.ts";
import * as clock from "./clock.ts";
import * as config from "./config.ts";
import * as db from "./db.ts";
import { ApiError, badRequest, forbidden, notFound } from "./errors.ts";
import * as idempotency from "./idempotency.ts";
import { logger } from "./log.ts";
import * as ops from "./ops.ts";
import * as refunds from "./refunds.ts";
import { buildStatement } from "./statements.ts";
import * as transfers from "./transfers.ts";

const log = logger("tally.api");
const access = logger("tally.access");

export const DEFAULT_STATEMENT_DAYS = 30;

type Action = (conn: pg.PoolClient, now: Date) => Promise<[object, string[]]>;

const unavailable = (code: string, message: string) => new ApiError(503, code, message);

export async function createApp(settings: config.Settings = config.load()): Promise<FastifyInstance> {
  await db.migrate(settings.databaseUrl);
  const pool = ops.makeApiPool(settings.databaseUrl);
  pool.on("error", (e) => log.error(`idle database connection failed: ${e.message}`));
  const client = new Redis(settings.redisUrl, { commandTimeout: 2000, maxRetriesPerRequest: 1 });
  client.on("error", (e) => log.error(`redis: ${e.message}`));
  const cache = new BalanceCache(client, settings.redisPrefix, settings.balanceTtlSeconds);
  const limiter = new RateLimiter(client, settings.redisPrefix, settings.rateLimitPerMinute);
  const directory = Directory.fromFile(settings.tokensFile);

  const app = Fastify({ logger: false });
  app.addHook("onClose", async () => {
    await pool.end();
    client.disconnect();
  });

  app.addHook("onRequest", async (request, reply) => {
    (request as any).startedAt = process.hrtime.bigint();
    const id = (request.headers["x-request-id"] as string) || randomBytes(6).toString("hex");
    (request as any).requestId = id;
    reply.header("X-Request-Id", id);
  });
  app.addHook("onResponse", async (request, reply) => {
    const route = request.routeOptions?.url ?? "unmatched";
    if (route === "/metrics") return;
    const seconds = Number(process.hrtime.bigint() - (request as any).startedAt) / 1e9;
    const path = request.url.split("?")[0];
    const id = (request as any).requestId;
    // Same route labels as the Python build: /accounts/{account_id}/balance
    const fastifyRoute = route.replace(/:id\b/g, "{account_id}").replace(/:(\w+)/g, "{$1}");
    ops.metrics.inc("tally_http_requests_total", { route: fastifyRoute, method: request.method, status: String(reply.statusCode) });
    ops.metrics.observe("tally_http_request_duration_seconds", { route: fastifyRoute }, seconds);
    access.info(`${request.method} ${path} ${reply.statusCode} ${(seconds * 1000).toFixed(1)}ms id=${id}`);
    ops.traces.record(id, request.method, path, request.headers, reply.statusCode, seconds);
    ops.audit.trace({ id, method: request.method, path, query: request.url.split("?")[1] ?? "", headers: request.headers,
      status: reply.statusCode, ms: Math.round(seconds * 10000) / 10, at: ops.utcnow() });
  });

  app.setErrorHandler((err: any, request, reply) => {
    if (err instanceof ApiError) {
      if (err.retryAfter) reply.header("Retry-After", String(err.retryAfter));
      return reply.code(err.status).send(err.body());
    }
    if (err instanceof ops.PoolTimeout || String(err?.message).includes("timeout exceeded when trying to connect")) {
      if (!(err instanceof ops.PoolTimeout)) ops.metrics.inc("tally_db_pool_timeouts_total");
      log.error(`${request.method} ${request.url}: ${err.message} (pool ${pool.totalCount}, idle ${pool.idleCount}, waiting ${pool.waitingCount})`);
      return reply.code(503).send(unavailable("unavailable", "the service is busy; try again").body());
    }
    if (err.statusCode && err.statusCode >= 400 && err.statusCode < 500) {
      return reply.code(400).send(badRequest("invalid_request", "the request body must be a JSON object").body());
    }
    log.error(`${request.method} ${request.url} failed: ${err?.stack ?? err}`);
    return reply.code(500).send({ error: { code: "internal", message: "internal error" } });
  });

  async function principal(request: FastifyRequest): Promise<Principal> {
    const who = directory.authenticate(request.headers.authorization);
    const [allowed, reset] = await limiter.allow(who.owner);
    if (!allowed) {
      const err = new ApiError(429, "rate_limited", "too many requests; slow down");
      err.retryAfter = reset;
      throw err;
    }
    return who;
  }

  async function admin(request: FastifyRequest): Promise<Principal> {
    const who = await principal(request);
    if (!isAdmin(who)) throw forbidden("admins only");
    return who;
  }

  function body(payload: unknown): Record<string, any> {
    if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
      throw badRequest("invalid_request", "the request body must be a JSON object");
    }
    return payload as Record<string, any>;
  }

  /** Run action(conn, now) in one transaction, remembering its response under the key. */
  async function idempotent(request: FastifyRequest, reply: FastifyReply, who: Principal, payload: object, action: Action) {
    const header = request.headers["idempotency-key"];
    const key = idempotency.checkKey(Array.isArray(header) ? header[0] : header);
    const now = clock.now();
    const path = request.url.split("?")[0];
    const outcome = await ops.transaction(pool, async (conn) => {
      if (key !== null) {
        const stored = await idempotency.claim(conn, who.owner, key, idempotency.requestHash(path, payload), now);
        if (stored !== null) return { replay: stored };
      }
      const [result, touched] = await action(conn, now);
      if (key !== null) await idempotency.record(conn, who.owner, key, 201, result);
      ops.audit.write({ at: clock.iso(now), by: who.owner, path, result });
      return { result, touched };
    });
    if ("replay" in outcome) {
      const [status, stored] = outcome.replay!;
      return reply.code(status).header("Idempotent-Replayed", "true").send(stored);
    }
    await cache.invalidate(...outcome.touched!);
    return reply.code(201).send(outcome.result);
  }

  app.get("/healthz", async () => ({ ok: true }));

  app.get("/metrics", async (request, reply) => reply.type("text/plain; version=0.0.4").send(ops.metrics.render()));

  app.post("/accounts", async (request, reply) => {
    const who = await principal(request);
    const account = await ops.withConn(pool, (conn) => accounts.createAccount(conn, who, body(request.body), clock.now()));
    return reply.code(201).send(account);
  });

  app.get<{ Params: { id: string } }>("/accounts/:id/balance", async (request) => {
    const who = await principal(request);
    const accountId = request.params.id;
    const account = await ops.withConn(pool, (conn) => accounts.getAccount(conn, accountId));
    requireOwner(who, account);
    let balance: number;
    try {
      balance = await ops.loadBalance(pool, cache, accountId);
    } catch (e) {
      if (e instanceof ops.BalanceTimeout) throw unavailable("balance_unavailable", "the balance couldn't be computed in time; try again");
      throw e;
    }
    return { account_id: accountId, currency: account.currency, balance, as_of: clock.iso(clock.now()) };
  });

  app.get<{ Params: { id: string }; Querystring: Record<string, string> }>("/accounts/:id/statement", async (request) => {
    const who = await principal(request);
    const params = request.query;
    let start: Date;
    let end: Date;
    try {
      end = "to" in params ? clock.parseInstant(params.to) : clock.now();
      start = "from" in params ? clock.parseInstant(params.from) : new Date(end.getTime() - DEFAULT_STATEMENT_DAYS * 86_400_000);
    } catch {
      throw badRequest("invalid_range", "from and to must be dates (2026-11-16) or timestamps with an offset");
    }
    if (start > end) throw badRequest("invalid_range", "from must not be after to");
    return ops.withConn(pool, async (conn) => {
      const account = await accounts.getAccount(conn, request.params.id);
      requireOwner(who, account);
      return buildStatement(conn, account, start, end);
    });
  });

  app.post("/transfers", async (request, reply) => {
    const who = await principal(request);
    const payload = body(request.body);
    return idempotent(request, reply, who, payload, async (conn, now) => {
      const t = await transfers.createTransfer(conn, who, payload, now, directory);
      return [t, [t.from_account, t.to_account]];
    });
  });

  app.post("/refunds", async (request, reply) => {
    const who = await principal(request);
    const payload = body(request.body);
    return idempotent(request, reply, who, payload, async (conn, now) => {
      const r = await refunds.createRefund(conn, who, payload, now, directory);
      const row = (await conn.query("SELECT from_account, to_account FROM transfers WHERE id = $1", [r.id])).rows[0];
      return [r, [row.from_account, row.to_account]];
    });
  });

  // What `amount` (minor units of `from`) is worth in `to`, at the FX provider's current rate.
  app.get<{ Querystring: Record<string, string> }>("/quotes", async (request) => {
    await principal(request);
    const { from = "", to = "", amount: raw = "" } = request.query;
    const amount = Number(raw);
    if (!/^\d+$/.test(raw) || !Number.isSafeInteger(amount)) throw badRequest("invalid_amount", "amount must be a whole number of minor units");
    if (!from || !to) throw badRequest("invalid_currency", "from and to are required");
    let data: any;
    try {
      data = await ops.fx.get("/v1/rates", { base: from, symbols: to });
    } catch (e) {
      if (e instanceof ops.FxUnavailable) throw unavailable("fx_unavailable", "currency rates are unavailable right now");
      throw e;
    }
    const rate = Number(data.rates[to]);
    return { from, to, amount, converted: Math.round(amount * rate), rate };
  });

  // Daily transfer volume for the last 7 days, with each day's total converted at that day's rate.
  // Used by finance's export job.
  app.get<{ Querystring: Record<string, string> }>("/reports/volume", async (request) => {
    await admin(request);
    if (!ops.flag("TALLY_REPORTS_ENABLED", "on")) throw notFound("not_found", "reports are disabled");
    const currency = request.query.currency ?? "USD";
    const target = request.query.in ?? "EUR";
    const [rows, rates] = await ops.transaction(pool, async (conn) => {
      const { rows } = await conn.query(
        "SELECT date_trunc('day', created_at) AS day, count(*) AS n, COALESCE(SUM(amount), 0) AS total " +
          "FROM transfers WHERE currency = $1 AND created_at > now() - interval '7 days' GROUP BY 1 ORDER BY 1",
        [currency],
      );
      try {
        const data = await ops.fx.get("/v1/rates/historical", { base: currency, symbols: target, days: 7 }, 30, 0);
        return [rows, data.rates];
      } catch (e) {
        if (e instanceof ops.FxUnavailable) throw unavailable("fx_unavailable", "historical rates are unavailable right now");
        throw e;
      }
    });
    const days = rows.map((r: any) => {
      const day = new Date(r.day).toISOString().slice(0, 10);
      const rate = Number(rates[day] ?? rates.default ?? 1);
      return { day, transfers: Number(r.n), total: Number(r.total), converted: Math.round(Number(r.total) * rate) };
    });
    return { currency, in: target, days };
  });

  // Recompute, one at a time, the balances that recently missed the cache.
  app.post("/admin/cache/warm", async (request) => {
    await admin(request);
    return { warmed: await ops.warm(pool, cache) };
  });

  app.get("/debug/requests", async (request) => {
    await admin(request);
    if (!ops.traces.enabled) throw notFound("not_found", "request traces are off (TALLY_REQUEST_TRACE_BUFFER)");
    return { held: ops.traces.items.length, recent: ops.traces.items.slice(-20).map(({ spans, ...t }: any) => t) };
  });

  return app;
}
