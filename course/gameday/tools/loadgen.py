"""Realistic traffic for tally: wallet users, merchant dashboards, the mobile app's currency
quotes, and scheduled jobs. Open loop (requests arrive at a rate whether or not earlier ones have
finished), like real users. Serves its own view of things on /metrics, the "synthetic
customers" signal, on LOADGEN_METRICS_PORT (default 28101).

Reads LOADGEN_STATE (course/gameday/state/loadgen.json) every 2 s: {"multiplier": 1.0, "ops": {"merchant_balance": 2.0},
"jobs": {"finance-export": {"state": "off", "rate": 2}}} (ops: extra multipliers for one kind of traffic)
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from urllib.parse import urlparse

BASE = urlparse(os.environ.get("TALLY_URL", "http://127.0.0.1:28080"))
STATE = os.environ.get("LOADGEN_STATE", "state/loadgen.json")
METRICS_PORT = int(os.environ.get("LOADGEN_METRICS_PORT", "28101"))
USERS = int(os.environ.get("LOADGEN_USERS", "200"))
MERCHANTS = int(os.environ.get("LOADGEN_MERCHANTS", "20"))
MAX_INFLIGHT = int(os.environ.get("LOADGEN_MAX_INFLIGHT", "600"))

# name: (requests per second at multiplier 1, client timeout s, client retries)
OPS = {
    "balance": (10.0, 5.0, 0),
    "merchant_balance": (4.0, 5.0, 2),  # merchant dashboards retry a failed refresh twice
    "transfer": (4.0, 5.0, 0),
    "statement": (3.0, 5.0, 0),
    "quote": (3.0, 2.0, 3),  # the mobile app retries a failed quote 3 times, at once
}
JOBS = {"finance-export": {"rate": 2.0, "timeout": 40.0}}

settings = {"multiplier": 1.0, "ops": {}, "jobs": {}}
inflight = 0
BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30)
counts: dict[tuple, int] = {}
hist: dict[str, list] = {}


def user() -> str:
    return f"u{random.randint(1, USERS):03d}"


def record(op: str, outcome: str, seconds: float) -> None:
    counts[(op, outcome)] = counts.get((op, outcome), 0) + 1
    h = hist.setdefault(op, [[0] * len(BUCKETS), 0.0, 0])
    for i, b in enumerate(BUCKETS):
        if seconds <= b:
            h[0][i] += 1
    h[1] += seconds
    h[2] += 1


def render() -> str:
    out = ["# HELP gameday_client_requests_total Requests made by synthetic customers, by outcome",
           "# TYPE gameday_client_requests_total counter"]
    out += [f'gameday_client_requests_total{{op="{o}",outcome="{r}"}} {n}' for (o, r), n in sorted(counts.items())]
    out.append("# TYPE gameday_client_latency_seconds histogram")
    for op, (bs, total, n) in sorted(hist.items()):
        out += [f'gameday_client_latency_seconds_bucket{{op="{op}",le="{b}"}} {c}' for b, c in zip(BUCKETS, bs)]
        out += [f'gameday_client_latency_seconds_bucket{{op="{op}",le="+Inf"}} {n}',
                f'gameday_client_latency_seconds_sum{{op="{op}"}} {total}', f'gameday_client_latency_seconds_count{{op="{op}"}} {n}']
    out += ["# TYPE gameday_client_inflight gauge", f"gameday_client_inflight {inflight}",
            "# TYPE gameday_traffic_multiplier gauge", f"gameday_traffic_multiplier {settings['multiplier']}"]
    return "\n".join(out) + "\n"


async def http(method: str, path: str, token: str, body: dict | None, timeout: float) -> int:
    """One request on a fresh connection. Returns the status, or raises."""
    async def go() -> int:
        reader, writer = await asyncio.open_connection(BASE.hostname, BASE.port or 80)
        try:
            data = json.dumps(body).encode() if body is not None else b""
            head = (f"{method} {path} HTTP/1.1\r\nHost: {BASE.hostname}\r\nAuthorization: Bearer {token}\r\n"
                    f"Connection: close\r\nContent-Length: {len(data)}\r\n")
            if body is not None:
                head += "Content-Type: application/json\r\n"
            writer.write(head.encode() + b"\r\n" + data)
            await writer.drain()
            line = await reader.readline()
            if not line:
                raise ConnectionError("empty response")
            status = int(line.split()[1])
            await reader.read()
            return status
        finally:
            writer.close()

    return await asyncio.wait_for(go(), timeout)


def request_for(op: str):
    if op == "balance":
        u = user()
        return "GET", f"/accounts/acc_{u}/balance", f"tok-{u}", None
    if op == "merchant_balance":
        m = f"m{random.randint(1, MERCHANTS):02d}"
        return "GET", f"/accounts/acc_{m}/balance", f"tok-{m}", None
    if op == "transfer":
        a, b = user(), user()
        while b == a:
            b = user()
        return "POST", "/transfers", f"tok-{a}", {"from_account": f"acc_{a}", "to_account": f"acc_{b}",
                                                  "amount": random.randint(100, 2500), "reference": "game day traffic"}
    if op == "statement":
        u = user()
        return "GET", f"/accounts/acc_{u}/statement", f"tok-{u}", None
    if op == "quote":
        u = user()
        to = random.choice(["EUR", "GBP", "JPY"])
        return "GET", f"/quotes?from=USD&to={to}&amount={random.randint(100, 100000)}", f"tok-{u}", None
    if op == "finance-export":
        return "GET", "/reports/volume?currency=USD&in=EUR", "tok-finance", None
    raise KeyError(op)


async def one(op: str, timeout: float, retries: int) -> None:
    global inflight
    inflight += 1
    try:
        method, path, token, body = request_for(op)
        for attempt in range(retries + 1):
            start = time.perf_counter()
            try:
                status = await http(method, path, token, body, timeout)
                outcome = "ok" if status < 400 else ("client_error" if status < 500 else "server_error")
            except asyncio.TimeoutError:
                outcome = "timeout"
            except (OSError, ConnectionError, ValueError, IndexError):
                outcome = "conn_error"
            record(op, outcome, time.perf_counter() - start)
            if outcome in ("ok", "client_error"):
                return
    finally:
        inflight -= 1


async def drive(op: str, rate_fn, timeout: float, retries: int) -> None:
    """Poisson arrivals at rate_fn() per second."""
    while True:
        rate = rate_fn()
        if rate <= 0:
            await asyncio.sleep(0.5)
            continue
        await asyncio.sleep(random.expovariate(rate))
        if inflight < MAX_INFLIGHT:
            asyncio.create_task(one(op, timeout, retries))
        else:
            record(op, "shed_by_client", 0.0)


async def watch_state() -> None:
    last = None
    while True:
        try:
            with open(STATE) as f:
                raw = f.read()
            if raw != last:
                data = json.loads(raw)
                settings["multiplier"] = float(data.get("multiplier", 1.0))
                settings["jobs"] = data.get("jobs", {})
                settings["ops"] = data.get("ops", {})
                last = raw
                print(f"loadgen: multiplier {settings['multiplier']}, jobs {settings['jobs']}", flush=True)
        except (OSError, ValueError):
            pass
        await asyncio.sleep(2)


def job_rate(name: str) -> float:
    j = settings["jobs"].get(name, {})
    return float(j.get("rate", JOBS[name]["rate"])) if j.get("state") == "on" else 0.0


def serve_metrics() -> None:
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            body = render().encode()
            self.send_response(200)
            self.send_header("content-type", "text/plain; version=0.0.4")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    ThreadingHTTPServer(("127.0.0.1", METRICS_PORT), H).serve_forever()


async def main() -> None:
    threading.Thread(target=serve_metrics, daemon=True).start()
    tasks = [asyncio.create_task(watch_state())]
    for op, (rate, timeout, retries) in OPS.items():
        tasks.append(asyncio.create_task(drive(op, lambda r=rate, o=op: r * settings["multiplier"] * float(settings["ops"].get(o, 1.0)), timeout, retries)))
    for name, j in JOBS.items():
        tasks.append(asyncio.create_task(drive(name, lambda n=name: job_rate(n), j["timeout"], 0)))
    print(f"loadgen: driving {BASE.geturl()}", flush=True)
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
