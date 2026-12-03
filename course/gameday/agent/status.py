"""python run.py status: the game-day dashboard, in the terminal.

    python run.py status            one screen: customers, tally's API, the worker, the database, recent changes and errors
    python run.py status --watch    the same, refreshed every 5 s (Ctrl-C to stop)

It reads the metrics the supervisor collects every 5 s (agent/metrics.py). Rates and latencies are
over the last minute; the trend lines cover the last 15 minutes, 30 s per character.
"""

from __future__ import annotations

import os
import sys
import time

from . import metrics, stack

BARS = "▁▁▂▃▄▅▆▇█"
OPS = ("balance", "merchant_balance", "transfer", "statement", "quote", "finance-export")
FAILING = {"outcome": "!~ok|client_error"}


def spark(values: list[float | None]) -> str:
    top = max((v for v in values if v is not None), default=0)
    if top <= 0:
        return "".join("·" if v is None else BARS[0] for v in values)
    return "".join("·" if v is None else BARS[min(8, round(8 * v / top))] for v in values)


def trend(samples: list[dict], fn, minutes: int = 15, step: int = 30) -> tuple[str, float]:
    """fn(window_samples) per `step` seconds over the last `minutes`, as a sparkline; and the latest value."""
    end = samples[-1]["t"] if samples else time.time()
    values = []
    for i in range(minutes * 60 // step, 0, -1):
        t1 = end - (i - 1) * step
        window = [s for s in samples if t1 - step - 5 <= s["t"] <= t1]
        values.append(fn(window) if len(window) >= 2 else None)
    return spark(values), next((v for v in reversed(values) if v is not None), 0.0)


def fmt_s(v: float | None) -> str:
    if v is None:
        return "-"
    return f"{v * 1000:.0f} ms" if v < 1 else f"{v:.1f} s"


def screen() -> str:
    samples = metrics.load(16 * 60)
    recent = [s for s in samples if s["t"] >= (samples[-1]["t"] if samples else 0) - 65]
    out = []
    env = stack.stack_env()
    lang = "Python" if env.get("TALLY_LANG") == "py" else "TypeScript"
    out.append(f"tally {env.get('TALLY_VERSION', '?')} ({lang})   {stack.iso(stack.now())}")
    if not samples:
        return "\n".join(out + ["", "No metrics yet: they're collected every 5 s while the stack runs (python run.py gameday-up)."])
    age = time.time() - samples[-1]["t"]
    if age > 20:
        out.append(f"!! the newest metrics are {age:.0f} s old: is the stack running? (python run.py ops status)")

    svcs = stack.services()
    down = [n for n in stack.SERVICES if svcs.get(n, {}).get("state") != "running"]
    restarts = ", ".join(f"{n} {svcs[n]['restarts']}" for n in stack.SERVICES if svcs.get(n, {}).get("restarts"))
    out.append("services: " + ("all running" if not down else "NOT RUNNING: " + ", ".join(down))
               + (f"   restarts since start: {restarts}" if restarts else ""))

    out.append("\nCustomers (synthetic, last minute)      ok/s    4xx/s   failing/s   p95")
    for op in OPS:
        ok = metrics.rate("gameday_client_requests_total", {"op": op, "outcome": "ok"}, 60, samples=recent)
        e4 = metrics.rate("gameday_client_requests_total", {"op": op, "outcome": "client_error"}, 60, samples=recent)
        bad = metrics.rate("gameday_client_requests_total", {"op": op, **FAILING}, 60, samples=recent)
        p95 = metrics.quantile(0.95, "gameday_client_latency_seconds", {"op": op}, 60, samples=recent)
        if ok or e4 or bad:
            flag = "  <-" if bad + e4 > 0.1 * max(ok + e4 + bad, 1) else ""
            out.append(f"  {op:<34} {ok:6.1f}   {e4:6.1f}   {bad:9.1f}   {fmt_s(p95):>7}{flag}")
    line, _ = trend(samples, lambda w: metrics.rate("gameday_client_requests_total", FAILING, 30, samples=w))
    out.append(f"  failing, last 15 min  {line}")

    out.append("\ntally API (last minute)                 req/s   5xx/s   4xx/s   p95")
    incs = metrics.increase("tally_http_requests_total", {"source": "tally"}, 60, recent)
    routes: dict[str, list[float]] = {}
    for k, (inc, span) in incs.items():
        labels = metrics.parse_key(k)[1]
        r = routes.setdefault(f"{labels.get('method', '')} {labels.get('route', '?')}", [0.0, 0.0, 0.0])
        per_s = inc / span if span > 0 else 0.0
        r[0] += per_s
        r[1] += per_s if labels.get("status", "").startswith("5") else 0
        r[2] += per_s if labels.get("status", "").startswith("4") else 0
    for route, (total, e5, e4) in sorted(routes.items(), key=lambda x: -x[1][0])[:10]:
        if total < 0.01:
            continue
        p95 = metrics.quantile(0.95, "tally_http_request_duration_seconds", {"route": route.split(" ", 1)[1]}, 60, samples=recent)
        out.append(f"  {route:<36} {total:6.1f}  {e5:6.1f}  {e4:6.1f}  {fmt_s(p95):>7}" + ("  <-" if e5 > 0.05 * max(total, 1) else ""))
    line, _ = trend(samples, lambda w: metrics.rate("tally_http_requests_total", {"status": "~5..", "source": "tally"}, 30, samples=w))
    out.append(f"  5xx, last 15 min      {line}")
    line, _ = trend(samples, lambda w: metrics.quantile(0.95, "tally_http_request_duration_seconds", {"source": "tally"}, 30, samples=w) or 0)
    out.append(f"  p95, last 15 min      {line}")

    v = lambda name, labels=None, agg="max": metrics.value(name, labels, agg, recent)
    pool = f"{v('tally_db_pool_in_use', {'source': 'tally'}) or 0:.0f} of {v('tally_db_pool_size', {'source': 'tally'}) or 0:.0f} in use, " \
           f"{v('tally_db_pool_waiting', {'source': 'tally'}) or 0:.0f} requests waiting"
    cache = metrics.increase("tally_cache_requests_total", {"source": "tally"}, 60, recent)
    hits = sum(i for k, (i, _) in cache.items() if 'result="hit"' in k)
    total = sum(i for i, _ in cache.values())
    out.append(f"\ntally:  connection pool {pool}   ·   balance cache hit rate {100 * hits / total:.0f}%" if total else
               f"\ntally:  connection pool {pool}")
    free, size = v("tally_log_volume_free_bytes", {"source": "tally"}), v("tally_log_volume_size_bytes", {"source": "tally"})
    if free is not None and size:
        out.append(f"        log volume {free / 2**20:.1f} MB free of {size / 2**20:.0f} MB ({100 * free / size:.0f}%)")

    starts = metrics.changes("tally_worker_start_time_seconds", None, 600, samples)
    worker_up = v("up", {"source": "worker"})
    out.append(f"worker: {'up' if worker_up else 'DOWN'}, started {starts} time(s) in the last 10 min   ·   webhook outbox: "
               f"{v('tally_outbox_deliveries', {'status': 'pending'}) or 0:.0f} pending, "
               f"{v('tally_outbox_deliveries', {'status': 'failed'}) or 0:.0f} failed")
    line, _ = trend(samples, lambda w: metrics.value("tally_outbox_deliveries", {"status": "pending"}, "max", w) or 0)
    out.append(f"        pending, last 15 min  {line}")

    sessions = metrics.select(recent[-1], "pg_sessions_count") if recent else {}
    by_app: dict[str, float] = {}
    for k, n in sessions.items():
        app = metrics.parse_key(k)[1].get("application", "?")
        if app != "gameday-monitor":
            by_app[app] = by_app.get(app, 0) + n
    out.append(f"database: {v('pg_lock_waits_waiting') or 0:.0f} lock waits   ·   oldest transaction "
               f"{v('pg_oldest_transaction_seconds') or 0:.0f} s   ·   sessions: "
               + ", ".join(f"{a} {n:.0f}" for a, n in sorted(by_app.items(), key=lambda x: -x[1])))
    fx_wait = v("deps_fx_waiting")
    q50 = metrics.quantile(0.5, "deps_request_duration_seconds", {"endpoint": "rates"}, 60, samples=recent)
    out.append(f"FX provider: median {fmt_s(q50)} per rate request, {fx_wait or 0:.0f} waiting")

    rows = stack.changes()[-5:]
    out.append("\nRecent changes (python run.py ops changes)")
    out += [f"  {at}  {who}: {what}" for at, who, what in rows] or ["  none"]

    out.append("\nRecent errors (python run.py ops logs <service>)")
    errs = []
    for svc in ("tally", "worker"):
        p = stack.LOGS / f"{svc}.log"
        if p.exists():
            with open(p, "rb") as f:
                f.seek(max(0, p.stat().st_size - 200_000))
                lines = f.read().decode(errors="replace").splitlines()
            errs += [(l[:24], svc, l[25:]) for l in lines if any(w in l for w in ("ERROR", "Error", "Traceback", "exited with code"))]
    errs.sort()
    out += [f"  {svc:<6} {t[11:19]}  {text[:110]}" for t, svc, text in errs[-5:]] or ["  none in the recent log"]
    return "\n".join(out)


def main(argv: list[str]) -> int:
    try:
        stack.ensure_state()
    except stack.StackError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    if "--watch" not in argv:
        print(screen())
        return 0
    try:
        while True:
            text = screen()
            sys.stdout.write("\033[H\033[2J" + text + "\n\n(refreshes every 5 s; Ctrl-C to stop)\n")
            sys.stdout.flush()
            time.sleep(5)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    os.chdir(stack.REPO)
    sys.exit(main(sys.argv[1:]))
