"""Operations support (tally 1.1): metrics, the audit trail, the FX client, request traces and
the balance loader. Everything here is configured from the environment; see tally/README.md,
"Operating tally".
"""

from __future__ import annotations

import json
import logging
import os
import resource
import threading
import time
from collections import deque
from datetime import datetime, timezone

import httpx
import psycopg
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row

log = logging.getLogger("tally.ops")


def env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def flag(name: str, default: str = "off") -> bool:
    return env(name, default).strip().lower() in ("1", "on", "true", "yes")


VERSION = env("TALLY_VERSION", "1.1.0")
STARTED = time.time()


# --- metrics (Prometheus text format, no dependencies) ------------------------------------------

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)


class Metrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.counters: dict[tuple, float] = {}
        self.hists: dict[tuple, list] = {}
        self.help: dict[str, tuple[str, str]] = {}
        self.gauges: list = []  # callables returning [(name, labels, value)]

    def describe(self, name: str, kind: str, text: str) -> None:
        self.help[name] = (kind, text)

    def inc(self, name: str, labels: dict | None = None, value: float = 1.0) -> None:
        key = (name, tuple(sorted((labels or {}).items())))
        with self.lock:
            self.counters[key] = self.counters.get(key, 0.0) + value

    def observe(self, name: str, labels: dict, value: float) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self.lock:
            h = self.hists.setdefault(key, [[0] * len(BUCKETS), 0.0, 0])
            for i, b in enumerate(BUCKETS):
                if value <= b:
                    h[0][i] += 1
            h[1] += value
            h[2] += 1

    def render(self) -> str:
        def lbl(pairs) -> str:
            return "{" + ",".join(f'{k}="{v}"' for k, v in pairs) + "}" if pairs else ""

        out, seen = [], set()

        def head(name):
            if name not in seen and name in self.help:
                kind, text = self.help[name]
                out.append(f"# HELP {name} {text}")
                out.append(f"# TYPE {name} {kind}")
            seen.add(name)

        with self.lock:
            counters = sorted(self.counters.items())
            hists = sorted(self.hists.items())
        for (name, labels), v in counters:
            head(name)
            out.append(f"{name}{lbl(labels)} {v}")
        for (name, labels), (counts, total, n) in hists:
            head(name)
            for b, c in zip(BUCKETS, counts):
                out.append(f"{name}_bucket{lbl(labels + (('le', str(b)),))} {c}")
            out.append(f"{name}_bucket{lbl(labels + (('le', '+Inf'),))} {n}")
            out.append(f"{name}_sum{lbl(labels)} {total}")
            out.append(f"{name}_count{lbl(labels)} {n}")
        for g in self.gauges:
            try:
                for name, labels, value in g():
                    head(name)
                    out.append(f"{name}{lbl(tuple(sorted(labels.items())))} {value}")
            except Exception as e:  # a broken gauge must not break the scrape
                log.warning("metrics gauge failed: %s", e)
        return "\n".join(out) + "\n"


metrics = Metrics()
for _name, _kind, _text in [
    ("tally_build_info", "gauge", "Version of tally running"),
    ("tally_http_requests_total", "counter", "HTTP requests by route, method and status"),
    ("tally_http_request_duration_seconds", "histogram", "HTTP request duration by route"),
    ("tally_db_pool_size", "gauge", "Connections the pool may open"),
    ("tally_db_pool_in_use", "gauge", "Connections lent out right now"),
    ("tally_db_pool_waiting", "gauge", "Requests waiting for a connection"),
    ("tally_db_pool_timeouts_total", "counter", "Requests that gave up waiting for a connection"),
    ("tally_cache_requests_total", "counter", "Balance cache lookups by result"),
    ("tally_balance_query_timeouts_total", "counter", "Balance computations cancelled by the statement timeout"),
    ("tally_fx_requests_total", "counter", "Calls to the FX provider by endpoint and outcome"),
    ("tally_audit_writes_total", "counter", "Audit records written, by result"),
    ("tally_log_volume_free_bytes", "gauge", "Free bytes on the log volume"),
    ("tally_log_volume_size_bytes", "gauge", "Size of the log volume"),
    ("tally_process_resident_memory_bytes", "gauge", "Resident memory of the process"),
    ("tally_process_cpu_seconds_total", "counter", "CPU time used by the process"),
    ("tally_process_start_time_seconds", "gauge", "When the process started (unix time)"),
    ("tally_request_traces", "gauge", "Request traces held in memory"),
]:
    metrics.describe(_name, _kind, _text)


def rss_bytes() -> int:
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except OSError:
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def _process_gauges():
    usage = resource.getrusage(resource.RUSAGE_SELF)
    yield "tally_build_info", {"version": VERSION, "language": "python"}, 1
    yield "tally_process_resident_memory_bytes", {}, rss_bytes()
    yield "tally_process_cpu_seconds_total", {}, round(usage.ru_utime + usage.ru_stime, 3)
    yield "tally_process_start_time_seconds", {}, int(STARTED)
    yield "tally_request_traces", {}, len(traces.items)
    d = os.path.dirname(audit.path) if audit.path else ""
    if d and os.path.isdir(d):
        st = os.statvfs(d)
        yield "tally_log_volume_free_bytes", {}, st.f_bavail * st.f_frsize
        yield "tally_log_volume_size_bytes", {}, st.f_blocks * st.f_frsize


metrics.gauges.append(_process_gauges)


# --- the API's connection pool -------------------------------------------------------------------

def make_api_pool(url: str) -> ConnectionPool:
    size = int(env("TALLY_DB_POOL_SIZE", "10"))
    timeout = float(env("TALLY_DB_POOL_TIMEOUT_SECONDS", "5"))
    pool = ConnectionPool(url, min_size=2, max_size=size, timeout=timeout,
                          kwargs={"row_factory": dict_row, "application_name": "tally-api"}, open=True)

    def gauges():
        s = pool.get_stats()
        size_now = s.get("pool_size", 0)
        yield "tally_db_pool_size", {}, size
        yield "tally_db_pool_in_use", {}, size_now - s.get("pool_available", 0)
        yield "tally_db_pool_waiting", {}, s.get("requests_waiting", 0)

    metrics.gauges.append(gauges)
    return pool


# --- audit trail ---------------------------------------------------------------------------------

class Audit:
    """Every money movement is written to the audit trail before its transaction commits. If the
    record can't be written, the movement doesn't happen (compliance requirement FIN-7)."""

    def __init__(self):
        self.path = env("TALLY_AUDIT_LOG", "/var/log/tally/audit.log")
        self.level = env("TALLY_AUDIT_LEVEL", "info").lower()
        self.lock = threading.Lock()

    def write(self, record: dict) -> None:
        if not self.path:
            return
        line = json.dumps(record, default=str) + "\n"
        try:
            with self.lock, open(self.path, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
            metrics.inc("tally_audit_writes_total", {"result": "ok"})
        except OSError as e:
            metrics.inc("tally_audit_writes_total", {"result": "error"})
            log.error("audit write failed (%s): %s", self.path, e)
            raise

    def trace(self, record: dict) -> None:
        """Request-level detail, only written at TALLY_AUDIT_LEVEL=trace. Never fails a request."""
        if self.level != "trace" or not self.path:
            return
        try:
            with self.lock, open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"trace": record}, default=str) + "\n")
        except OSError:
            pass


audit = Audit()


# --- request traces (GET /debug/requests) --------------------------------------------------------

class Traces:
    """Recent request traces for debugging slow requests. Each trace keeps its spans and headers."""

    def __init__(self):
        self.enabled = flag("TALLY_REQUEST_TRACE_BUFFER")
        self.items: list[dict] = []
        self.by_id: dict[str, dict] = {}

    def record(self, request_id: str, method: str, path: str, headers: dict, status: int, seconds: float) -> None:
        if not self.enabled:
            return
        trace = {
            "id": request_id, "method": method, "path": path, "status": status, "seconds": seconds,
            "headers": dict(headers), "at": time.time(),
            "spans": [{"name": f"span-{i}", "start": time.time(), "attrs": {"path": path, "i": str(i) * 8}} for i in range(3)],
        }
        self.items.append(trace)
        self.by_id[request_id] = trace  # looked up by id from the debug page

    def recent(self, n: int = 20) -> list[dict]:
        return self.items[-n:]


traces = Traces()


# --- FX provider client ---------------------------------------------------------------------------

class FxUnavailable(Exception):
    pass


class Fx:
    def __init__(self):
        self.url = env("TALLY_FX_URL", "http://localhost:18081").rstrip("/")
        self.timeout = float(env("TALLY_FX_TIMEOUT_SECONDS", "1"))
        self.retries = int(env("TALLY_FX_RETRIES", "3"))
        self.breaker = flag("TALLY_FX_BREAKER")
        self.failures = 0
        self.open_until = 0.0
        self.client = httpx.Client(timeout=self.timeout)

    def get(self, endpoint: str, params: dict, timeout: float | None = None, retries: int | None = None) -> dict:
        attempts = 1 + (self.retries if retries is None else retries)
        last = "no attempt"
        for attempt in range(1, attempts + 1):
            if self.breaker and time.time() < self.open_until:
                metrics.inc("tally_fx_requests_total", {"endpoint": endpoint, "outcome": "breaker_open"})
                raise FxUnavailable("circuit open")
            try:
                r = self.client.get(self.url + endpoint, params=params, timeout=timeout or self.timeout)
                if r.status_code >= 500:
                    raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
                r.raise_for_status()
                metrics.inc("tally_fx_requests_total", {"endpoint": endpoint, "outcome": "ok"})
                self.failures = 0
                return r.json()
            except httpx.TimeoutException as e:
                outcome, last = "timeout", f"{type(e).__name__}"
            except httpx.HTTPError as e:
                outcome, last = "error", f"{type(e).__name__}: {e}"
            metrics.inc("tally_fx_requests_total", {"endpoint": endpoint, "outcome": outcome})
            self.failures += 1
            if self.breaker and self.failures >= 5:
                self.open_until = time.time() + 10
            log.warning("fx %s failed (attempt %s of %s): %s", endpoint, attempt, attempts, last)
        raise FxUnavailable(last)


fx = Fx()


# --- balances: statement timeout, coalescing, warm list --------------------------------------------

BALANCE_TIMEOUT_MS = int(env("TALLY_BALANCE_QUERY_TIMEOUT_MS", "2000"))
COALESCE = flag("TALLY_CACHE_COALESCE")
recent_misses: deque[str] = deque(maxlen=200)
_inflight: dict[str, threading.Event] = {}
_inflight_lock = threading.Lock()


class BalanceTimeout(Exception):
    pass


def compute_balance(conn, account_id: str, timeout_ms: int = BALANCE_TIMEOUT_MS) -> int:
    try:
        with conn.transaction():
            conn.execute("SELECT set_config('statement_timeout', %s, true)", (str(timeout_ms),))
            row = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) AS balance FROM ledger_entries WHERE account_id = %s", (account_id,)
            ).fetchone()
            conn.execute("SELECT set_config('statement_timeout', '0', true)")
        return int(row["balance"])
    except psycopg.errors.QueryCanceled:
        metrics.inc("tally_balance_query_timeouts_total")
        log.warning("balance for %s cancelled after %s ms (statement timeout)", account_id, timeout_ms)
        raise BalanceTimeout(account_id) from None


def load_balance(conn, cache, account_id: str) -> int:
    """The balance from the cache, or computed and cached."""
    balance = cache.get(account_id)
    if balance is not None:
        metrics.inc("tally_cache_requests_total", {"result": "hit"})
        return balance
    metrics.inc("tally_cache_requests_total", {"result": "miss"})
    recent_misses.append(account_id)
    if not COALESCE:
        balance = compute_balance(conn, account_id)
        cache.put(account_id, balance)
        return balance
    with _inflight_lock:
        event = _inflight.get(account_id)
        leader = event is None
        if leader:
            event = _inflight[account_id] = threading.Event()
    if not leader:
        event.wait(BALANCE_TIMEOUT_MS / 1000)
        balance = cache.get(account_id)
        if balance is None:
            raise BalanceTimeout(account_id)
        return balance
    try:
        balance = compute_balance(conn, account_id)
        cache.put(account_id, balance)
        return balance
    finally:
        with _inflight_lock:
            _inflight.pop(account_id, None)
        event.set()


def warm(pool, cache) -> int:
    """Recompute the balances that recently missed the cache, one at a time, without a timeout."""
    ids = list(dict.fromkeys(reversed(recent_misses)))
    done = 0
    for account_id in ids:
        with pool.connection() as conn:
            cache.put(account_id, compute_balance(conn, account_id, timeout_ms=0))
        done += 1
    return done


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
