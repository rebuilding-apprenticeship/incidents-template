"""The background worker: nightly statements and webhook delivery.

`python -m tally worker` loops forever; `python -m tally worker --once [--now <instant>]` does one
pass and prints what it did, which is how tests drive it.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timedelta, timezone

from psycopg.types.json import Jsonb

from . import clock, webhooks
from .statements import build_statement

log = logging.getLogger("tally.worker")


def statement_period(now: datetime) -> tuple[datetime, datetime]:
    """The previous whole UTC day."""
    end = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return end - timedelta(days=1), end


def generate_statements(pool, now: datetime) -> int:
    start, end = statement_period(now)
    made = 0
    with pool.connection() as conn:
        accounts = conn.execute(
            "SELECT a.* FROM accounts a WHERE a.created_at < %s AND NOT EXISTS "
            "(SELECT 1 FROM statements s WHERE s.account_id = a.id AND s.period_start = %s) ORDER BY a.id",
            (end, start),
        ).fetchall()
    for account in accounts:
        with pool.connection() as conn:
            body = build_statement(conn, account, start, end)
            row = conn.execute(
                "INSERT INTO statements (account_id, period_start, period_end, body, generated_at) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING account_id",
                (account["id"], start, end, Jsonb(body), clock.now()),
            ).fetchone()
            made += row is not None
    return made


def run_once(pool, settings, now: datetime | None = None) -> dict[str, int]:
    now = now or clock.now()
    summary = {"statements": generate_statements(pool, now)}
    summary.update(webhooks.deliver_due(pool, now, settings.webhook_timeout_seconds))
    return summary


class _Stats:
    passes = 0
    failures = 0
    delivered = 0
    retried = 0
    failed = 0
    last_success = 0.0
    started = time.time()


def _serve_metrics(port: int) -> None:
    """GET /metrics on the worker (tally 1.1)."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            s = _Stats
            body = "\n".join([
                "# TYPE tally_worker_passes_total counter", f"tally_worker_passes_total {s.passes}",
                "# TYPE tally_worker_pass_failures_total counter", f"tally_worker_pass_failures_total {s.failures}",
                "# TYPE tally_worker_deliveries_total counter",
                f'tally_worker_deliveries_total{{result="delivered"}} {s.delivered}',
                f'tally_worker_deliveries_total{{result="retried"}} {s.retried}',
                f'tally_worker_deliveries_total{{result="failed"}} {s.failed}',
                "# TYPE tally_worker_last_success_timestamp_seconds gauge",
                f"tally_worker_last_success_timestamp_seconds {s.last_success}",
                "# TYPE tally_worker_start_time_seconds gauge", f"tally_worker_start_time_seconds {int(s.started)}",
            ]) + "\n"
            self.send_response(200)
            self.send_header("content-type", "text/plain; version=0.0.4")
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def run_forever(pool, settings, interval: float | None = None) -> None:
    """Loop until stopped. tally 1.1 is crash-only: an unexpected error ends the process
    (TALLY_WORKER_EXIT_ON_ERROR, on by default) and the supervisor starts a fresh one."""
    interval = interval if interval is not None else float(os.environ.get("TALLY_WORKER_INTERVAL_SECONDS", "1"))
    exit_on_error = os.environ.get("TALLY_WORKER_EXIT_ON_ERROR", "on").lower() in ("1", "on", "true", "yes")
    port = int(os.environ.get("TALLY_WORKER_METRICS_PORT", "0"))
    if port:
        _serve_metrics(port)
    log.info("worker started (interval %ss)", interval)
    while True:
        try:
            summary = run_once(pool, settings)
            _Stats.passes += 1
            _Stats.last_success = time.time()
            _Stats.delivered += summary.get("delivered", 0)
            _Stats.retried += summary.get("retried", 0)
            _Stats.failed += summary.get("failed", 0)
            if any(summary.values()):
                log.info("worker pass: %s", json.dumps(summary))
        except Exception:
            _Stats.failures += 1
            log.exception("worker pass failed")
            if exit_on_error:
                log.critical("worker exiting after an unexpected error; the supervisor will restart it")
                logging.shutdown()
                os._exit(1)
        time.sleep(interval)
