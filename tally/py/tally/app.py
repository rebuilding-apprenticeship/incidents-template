"""The HTTP API."""

from __future__ import annotations

import logging
import secrets
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

import redis
from fastapi import Body, Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from psycopg_pool import PoolTimeout

from . import accounts, clock, config, idempotency, ops, refunds, transfers
from .auth import Directory, Principal, require_owner
from .cache import BalanceCache, RateLimiter
from .errors import ApiError, bad_request, forbidden, not_found
from .statements import build_statement

log = logging.getLogger("tally.api")
access = logging.getLogger("tally.access")

DEFAULT_STATEMENT_DAYS = 30


def unavailable(code: str, message: str) -> ApiError:
    return ApiError(503, code, message)


def create_app(settings: config.Settings | None = None) -> FastAPI:
    settings = settings or config.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from . import db

        db.migrate(settings.database_url)
        app.state.pool = ops.make_api_pool(settings.database_url)
        client = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=2)
        app.state.cache = BalanceCache(client, settings.redis_prefix, settings.balance_ttl_seconds)
        app.state.limiter = RateLimiter(client, settings.redis_prefix, settings.rate_limit_per_minute)
        app.state.directory = Directory.from_file(settings.tokens_file)
        log.info("tally %s started (pool %s, fx %s)", ops.VERSION, ops.env("TALLY_DB_POOL_SIZE", "10"), ops.fx.url)
        yield
        app.state.pool.close()
        client.close()

    app = FastAPI(title="tally", version=ops.VERSION, lifespan=lifespan)

    @app.middleware("http")
    async def observe(request: Request, call_next):
        start = time.perf_counter()
        request_id = request.headers.get("x-request-id") or secrets.token_hex(6)
        try:
            response = await call_next(request)
        except Exception as e:  # anything not turned into a response below
            log.exception("%s %s failed: %s", request.method, request.url.path, e)
            response = JSONResponse({"error": {"code": "internal", "message": "internal error"}}, status_code=500)
        seconds = time.perf_counter() - start
        route = getattr(request.scope.get("route"), "path", "unmatched")
        if route != "/metrics":
            ops.metrics.inc("tally_http_requests_total", {"route": route, "method": request.method, "status": str(response.status_code)})
            ops.metrics.observe("tally_http_request_duration_seconds", {"route": route}, seconds)
            access.info("%s %s %s %.1fms id=%s", request.method, request.url.path, response.status_code, seconds * 1000, request_id)
            ops.traces.record(request_id, request.method, request.url.path, request.headers, response.status_code, seconds)
            ops.audit.trace({"id": request_id, "method": request.method, "path": request.url.path,
                             "query": str(request.url.query), "headers": dict(request.headers),
                             "status": response.status_code, "ms": round(seconds * 1000, 1), "at": ops.utcnow()})
        response.headers["X-Request-Id"] = request_id
        return response

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        headers = {"Retry-After": str(exc.retry_after)} if getattr(exc, "retry_after", None) else None
        return JSONResponse(exc.body(), status_code=exc.status, headers=headers)

    @app.exception_handler(PoolTimeout)
    async def pool_timeout(request: Request, exc: PoolTimeout):
        ops.metrics.inc("tally_db_pool_timeouts_total")
        s = request.app.state.pool.get_stats()
        log.error("%s %s: no database connection within %ss (pool %s, available %s, waiting %s)",
                  request.method, request.url.path, request.app.state.pool.timeout,
                  s.get("pool_size"), s.get("pool_available"), s.get("requests_waiting"))
        return JSONResponse(unavailable("unavailable", "the service is busy; try again").body(), status_code=503)

    @app.exception_handler(RequestValidationError)
    async def invalid_body(request: Request, exc: RequestValidationError):
        return JSONResponse(bad_request("invalid_request", "the request body must be a JSON object").body(), status_code=400)

    def principal(request: Request, authorization: str | None = Header(default=None)) -> Principal:
        who = request.app.state.directory.authenticate(authorization)
        allowed, reset = request.app.state.limiter.allow(who.owner)
        if not allowed:
            err = ApiError(429, "rate_limited", "too many requests; slow down")
            err.retry_after = reset
            raise err
        return who

    def admin(who: Principal = Depends(principal)) -> Principal:
        if not who.is_admin:
            raise forbidden("admins only")
        return who

    def body(payload: Any) -> dict:
        if not isinstance(payload, dict):
            raise bad_request("invalid_request", "the request body must be a JSON object")
        return payload

    def idempotent(request: Request, who: Principal, key: str | None, payload: dict, action) -> JSONResponse:
        """Run action(conn, now) in one transaction, remembering its response under the key."""
        key = idempotency.check_key(key)
        now = clock.now()
        with request.app.state.pool.connection() as conn:
            with conn.transaction():
                if key is not None:
                    stored = idempotency.claim(conn, who.owner, key, idempotency.request_hash(request.url.path, payload), now)
                    if stored is not None:
                        return JSONResponse(stored[1], status_code=stored[0], headers={"Idempotent-Replayed": "true"})
                result, touched = action(conn, now)
                if key is not None:
                    idempotency.record(conn, who.owner, key, 201, result)
                ops.audit.write({"at": clock.iso(now), "by": who.owner, "path": request.url.path, "result": result})
        request.app.state.cache.invalidate(*touched)
        return JSONResponse(result, status_code=201)

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/metrics")
    async def metrics():  # on the event loop, so a scrape still answers when the worker threads are busy
        return PlainTextResponse(ops.metrics.render(), media_type="text/plain; version=0.0.4")

    @app.post("/accounts", status_code=201)
    def create_account(request: Request, payload: Any = Body(default=None), who: Principal = Depends(principal)):
        with request.app.state.pool.connection() as conn:
            return accounts.create_account(conn, who, body(payload), clock.now())

    @app.get("/accounts/{account_id}/balance")
    def get_balance(account_id: str, request: Request, who: Principal = Depends(principal)):
        with request.app.state.pool.connection() as conn:
            account = accounts.get_account(conn, account_id)
            require_owner(who, account)
            try:
                balance = ops.load_balance(conn, request.app.state.cache, account_id)
            except ops.BalanceTimeout:
                raise unavailable("balance_unavailable", "the balance couldn't be computed in time; try again")
        return {"account_id": account_id, "currency": account["currency"], "balance": balance, "as_of": clock.iso(clock.now())}

    @app.get("/accounts/{account_id}/statement")
    def get_statement(account_id: str, request: Request, who: Principal = Depends(principal)):
        params = request.query_params
        try:
            end = clock.parse_instant(params["to"]) if "to" in params else clock.now()
            start = clock.parse_instant(params["from"]) if "from" in params else end - timedelta(days=DEFAULT_STATEMENT_DAYS)
        except ValueError:
            raise bad_request("invalid_range", "from and to must be dates (2026-11-16) or timestamps with an offset")
        if start > end:
            raise bad_request("invalid_range", "from must not be after to")
        with request.app.state.pool.connection() as conn:
            account = accounts.get_account(conn, account_id)
            require_owner(who, account)
            return build_statement(conn, account, start, end)

    @app.post("/transfers")
    def create_transfer(request: Request, payload: Any = Body(default=None), who: Principal = Depends(principal),
                        idempotency_key: str | None = Header(default=None)):
        payload = body(payload)
        directory = request.app.state.directory

        def action(conn, now):
            t = transfers.create_transfer(conn, who, payload, now, directory)
            return t, (t["from_account"], t["to_account"])

        return idempotent(request, who, idempotency_key, payload, action)

    @app.post("/refunds")
    def create_refund(request: Request, payload: Any = Body(default=None), who: Principal = Depends(principal),
                      idempotency_key: str | None = Header(default=None)):
        payload = body(payload)
        directory = request.app.state.directory

        def action(conn, now):
            r = refunds.create_refund(conn, who, payload, now, directory)
            row = conn.execute("SELECT from_account, to_account FROM transfers WHERE id = %s", (r["id"],)).fetchone()
            return r, (row["from_account"], row["to_account"])

        return idempotent(request, who, idempotency_key, payload, action)

    @app.get("/quotes")
    def get_quote(request: Request, who: Principal = Depends(principal)):
        """What `amount` (minor units of `from`) is worth in `to`, at the FX provider's current rate."""
        p = request.query_params
        src, dst = p.get("from", ""), p.get("to", "")
        try:
            amount = int(p.get("amount", ""))
        except ValueError:
            raise bad_request("invalid_amount", "amount must be a whole number of minor units")
        if not src or not dst:
            raise bad_request("invalid_currency", "from and to are required")
        try:
            data = ops.fx.get("/v1/rates", {"base": src, "symbols": dst})
        except ops.FxUnavailable:
            raise unavailable("fx_unavailable", "currency rates are unavailable right now")
        rate = float(data["rates"][dst])
        return {"from": src, "to": dst, "amount": amount, "converted": round(amount * rate), "rate": rate}

    @app.get("/reports/volume")
    def volume_report(request: Request, who: Principal = Depends(admin)):
        """Daily transfer volume for the last 7 days, with each day's total converted at that day's rate.
        Used by finance's export job."""
        if not ops.flag("TALLY_REPORTS_ENABLED", "on"):
            raise not_found("not_found", "reports are disabled")
        currency = request.query_params.get("currency", "USD")
        target = request.query_params.get("in", "EUR")
        with request.app.state.pool.connection() as conn:
            with conn.transaction():
                rows = conn.execute(
                    "SELECT date_trunc('day', created_at) AS day, count(*) AS n, COALESCE(SUM(amount), 0) AS total "
                    "FROM transfers WHERE currency = %s AND created_at > now() - interval '7 days' GROUP BY 1 ORDER BY 1",
                    (currency,),
                ).fetchall()
                try:
                    rates = ops.fx.get("/v1/rates/historical", {"base": currency, "symbols": target, "days": 7},
                                       timeout=30, retries=0)["rates"]
                except ops.FxUnavailable:
                    raise unavailable("fx_unavailable", "historical rates are unavailable right now")
        days = []
        for r in rows:
            day = r["day"].date().isoformat()
            rate = float(rates.get(day, rates.get("default", 1.0)))
            days.append({"day": day, "transfers": int(r["n"]), "total": int(r["total"]), "converted": round(int(r["total"]) * rate)})
        return {"currency": currency, "in": target, "days": days}

    @app.post("/admin/cache/warm")
    def warm_cache(request: Request, who: Principal = Depends(admin)):
        """Recompute, one at a time, the balances that recently missed the cache."""
        return {"warmed": ops.warm(request.app.state.pool, request.app.state.cache)}

    @app.get("/debug/requests")
    def debug_requests(who: Principal = Depends(admin)):
        if not ops.traces.enabled:
            raise not_found("not_found", "request traces are off (TALLY_REQUEST_TRACE_BUFFER)")
        return {"held": len(ops.traces.items), "recent": [{k: v for k, v in t.items() if k != "spans"} for t in ops.traces.recent()]}

    return app
