"""tally's outside world, as one small process:

- the FX provider on DEPS_FX_PORT (default 28081: GET /v1/rates, GET /v1/rates/historical)
- partner webhook receivers on DEPS_HOOKS_PORT (default 28082: POST /hooks/<owner>)
- GET /metrics on the FX port for both

The FX provider has finite capacity, like a real one: `concurrency` requests are served at once,
each taking `service_ms`; up to 200 more wait in line, and beyond that it answers 503 at once.
POST /admin/config {"service_ms": .., "concurrency": ..} changes that (the fault injector uses it).

The webhook receivers answer at once, unless some partners are slow: POST /admin/config on the
hooks port {"slow": ["u042", ..], "delay_ms": N} makes those owners' receivers take N ms to answer.
"""

from __future__ import annotations

import json
import os
import random
import threading
import time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DEFAULTS = {"service_ms": 100, "concurrency": 16, "queue_limit": 200, "historical_ms": 8000}
cfg = dict(DEFAULTS)
lock = threading.Lock()
cond = threading.Condition(lock)
state = {"busy": 0, "waiting": 0}
counts: dict[tuple, int] = {}
hist: dict[str, list] = {}
BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30)
RATES = {"USD": 1.0, "EUR": 0.92, "GBP": 0.79, "JPY": 151.3, "KWD": 0.307}
HOOKS_DEFAULTS = {"slow": [], "delay_ms": 0}
hooks_cfg = dict(HOOKS_DEFAULTS)


def count(service: str, endpoint: str, status: int, seconds: float) -> None:
    with lock:
        k = (service, endpoint, str(status))
        counts[k] = counts.get(k, 0) + 1
        h = hist.setdefault(endpoint, [[0] * len(BUCKETS), 0.0, 0])
        for i, b in enumerate(BUCKETS):
            if seconds <= b:
                h[0][i] += 1
        h[1] += seconds
        h[2] += 1


def metrics() -> str:
    with lock:
        out = ["# TYPE deps_requests_total counter"]
        out += [f'deps_requests_total{{service="{s}",endpoint="{e}",status="{c}"}} {n}' for (s, e, c), n in sorted(counts.items())]
        out.append("# TYPE deps_request_duration_seconds histogram")
        for e, (bs, total, n) in sorted(hist.items()):
            out += [f'deps_request_duration_seconds_bucket{{endpoint="{e}",le="{b}"}} {c}' for b, c in zip(BUCKETS, bs)]
            out += [f'deps_request_duration_seconds_bucket{{endpoint="{e}",le="+Inf"}} {n}',
                    f'deps_request_duration_seconds_sum{{endpoint="{e}"}} {total}', f'deps_request_duration_seconds_count{{endpoint="{e}"}} {n}']
        out += ["# TYPE deps_fx_busy gauge", f"deps_fx_busy {state['busy']}",
                "# TYPE deps_fx_waiting gauge", f"deps_fx_waiting {state['waiting']}",
                "# TYPE deps_fx_capacity_per_second gauge", f"deps_fx_capacity_per_second {cfg['concurrency'] * 1000 / max(cfg['service_ms'], 1):.2f}"]
    return "\n".join(out) + "\n"


def serve_rate() -> bool:
    """Wait for a slot, hold it for service_ms. False if the line is full."""
    with cond:
        if state["waiting"] >= cfg["queue_limit"]:
            return False
        state["waiting"] += 1
        while state["busy"] >= cfg["concurrency"]:
            cond.wait()
        state["waiting"] -= 1
        state["busy"] += 1
        service = cfg["service_ms"] / 1000
    time.sleep(service * random.uniform(0.8, 1.2))
    with cond:
        state["busy"] -= 1
        cond.notify()
    return True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    service = "fx"

    def reply(self, status: int, body, ctype: str = "application/json") -> None:
        data = (json.dumps(body) if ctype == "application/json" else body).encode()
        try:
            self.send_response(status)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the caller gave up; the work was done anyway

    def log_message(self, *args):
        pass

    def do_GET(self):
        start = time.perf_counter()
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/metrics":
            return self.reply(200, metrics(), "text/plain; version=0.0.4")
        if url.path == "/healthz":
            return self.reply(200, {"ok": True})
        if url.path == "/v1/rates":
            if not serve_rate():
                count("fx", "rates", 503, time.perf_counter() - start)
                return self.reply(503, {"error": "over capacity"})
            base, sym = q.get("base", "USD"), q.get("symbols", "EUR")
            if base not in RATES or sym not in RATES:
                count("fx", "rates", 400, time.perf_counter() - start)
                return self.reply(400, {"error": "unknown currency"})
            count("fx", "rates", 200, time.perf_counter() - start)
            return self.reply(200, {"base": base, "rates": {sym: round(RATES[sym] / RATES[base], 6)}})
        if url.path == "/v1/rates/historical":
            # The batch API: slow by design (it's meant for overnight jobs).
            time.sleep(cfg["historical_ms"] / 1000)
            days = int(q.get("days", "7"))
            sym = q.get("symbols", "EUR")
            rates = {(date.today() - timedelta(days=i)).isoformat(): RATES.get(sym, 1.0) for i in range(days + 1)}
            count("fx", "historical", 200, time.perf_counter() - start)
            return self.reply(200, {"rates": rates})
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length) if length else b""
        url = urlparse(self.path)
        if url.path == "/admin/config":
            body = json.loads(raw or b"{}")
            with cond:
                cfg.clear()
                cfg.update(DEFAULTS)
                cfg.update({k: v for k, v in body.items() if k in DEFAULTS})
                cond.notify_all()
            return self.reply(200, cfg)
        self.reply(404, {"error": "not found"})


class HooksHandler(Handler):
    def do_GET(self):
        self.reply(200, {"ok": True})

    def do_POST(self):
        start = time.perf_counter()
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length) if length else b""
        if self.path == "/admin/config":
            body = json.loads(raw or b"{}")
            with lock:
                hooks_cfg.clear()
                hooks_cfg.update(HOOKS_DEFAULTS)
                hooks_cfg.update({k: v for k, v in body.items() if k in HOOKS_DEFAULTS})
            return self.reply(200, hooks_cfg)
        owner = self.path.split("/")[2] if self.path.startswith("/hooks/") else ""
        with lock:
            delay = hooks_cfg["delay_ms"] / 1000 if owner in hooks_cfg["slow"] else 0
        if delay:
            time.sleep(delay)  # this partner's receiver is slow to acknowledge
        ok = self.path.startswith("/hooks/") and self.headers.get("X-Tally-Signature", "").startswith("sha256=")
        count("hooks", "deliveries", 200 if ok else 400, time.perf_counter() - start)
        self.reply(200 if ok else 400, {"ok": ok})


def main() -> None:
    fx_port, hooks_port = int(os.environ.get("DEPS_FX_PORT", "28081")), int(os.environ.get("DEPS_HOOKS_PORT", "28082"))
    hooks = ThreadingHTTPServer(("127.0.0.1", hooks_port), HooksHandler)
    hooks.daemon_threads = True
    threading.Thread(target=hooks.serve_forever, daemon=True).start()
    s = ThreadingHTTPServer(("127.0.0.1", fx_port), Handler)
    s.daemon_threads = True
    s.request_queue_size = 512
    print(f"deps: fx on :{fx_port}, hooks on :{hooks_port}", flush=True)
    s.serve_forever()


if __name__ == "__main__":
    main()
