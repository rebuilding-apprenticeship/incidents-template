"""Metrics without Prometheus. Every 5 s the supervisor scrapes tally, the worker, the load
generator (the synthetic customers) and the FX provider, asks Postgres a few questions, and appends
one sample to course/gameday/state/metrics.jsonl. `python run.py status` and the scenario checks read it
back with the small set of queries below.

A sample is {"t": unix time, "s": {"name{label=\"value\",…}": number}}. Each series also carries a
`source` label: tally, worker, loadgen, deps or db. About 30 minutes are kept.

Queries take a label filter: {"route": "/transfers"} matches exactly, "~5.." is a regular
expression, "!~ok|client_error" excludes, "!x" is not equal.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from pathlib import Path

from . import stack

FILE = stack.STATE / "metrics.jsonl"
INTERVAL = 5.0
KEEP_SECONDS = 30 * 60
SOURCES = {"tally": stack.PORTS["tally"], "worker": stack.PORTS["worker"], "loadgen": stack.PORTS["loadgen"], "deps": stack.PORTS["fx"]}

DB_QUERY = """
SELECT json_build_object(
  'outbox', (SELECT coalesce(json_object_agg(status, n), '{}') FROM (SELECT status, count(*) n FROM webhook_deliveries GROUP BY status) o),
  'lock_waits', (SELECT count(*) FROM pg_locks WHERE NOT granted),
  'oldest_xact', (SELECT coalesce(max(extract(epoch FROM now() - xact_start)), 0) FROM pg_stat_activity
                  WHERE datname = current_database() AND pid <> pg_backend_pid()),
  'oldest_query', (SELECT coalesce(max(extract(epoch FROM now() - query_start)) FILTER (WHERE state = 'active'), 0)
                   FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()),
  'sessions', (SELECT coalesce(json_agg(s), '[]') FROM (
      SELECT coalesce(nullif(application_name, ''), '(none)') app, usename usr, coalesce(state, 'unknown') state,
             coalesce(wait_event_type, 'none') wait, count(*) n
        FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() GROUP BY 1, 2, 3, 4) s))
"""

LINE = re.compile(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{(.*)\})?\s+(\S+)')
LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')


# --- collecting --------------------------------------------------------------------------------------

def key(name: str, labels: dict[str, str]) -> str:
    return name + "{" + ",".join(f'{k}="{v}"' for k, v in sorted(labels.items())) + "}"


def parse_key(k: str) -> tuple[str, dict[str, str]]:
    name, _, rest = k.partition("{")
    return name, dict(LABEL.findall(rest))


def parse_text(text: str, source: str) -> dict[str, float]:
    out = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        m = LINE.match(line)
        if not m:
            continue
        try:
            value = float(m.group(4))
        except ValueError:
            continue
        labels = dict(LABEL.findall(m.group(3) or ""))
        labels["source"] = source
        out[key(m.group(1), labels)] = value
    return out


def scrape_db() -> dict[str, float]:
    data = json.loads(stack.psql(DB_QUERY, app="gameday-monitor", timeout=4))
    out = {key("pg_lock_waits_waiting", {"source": "db"}): data["lock_waits"],
           key("pg_oldest_transaction_seconds", {"source": "db"}): data["oldest_xact"],
           key("pg_oldest_query_seconds", {"source": "db"}): data["oldest_query"]}
    for status in ("pending", "delivered", "failed"):
        out[key("tally_outbox_deliveries", {"status": status, "source": "db"})] = data["outbox"].get(status, 0)
    for s in data["sessions"]:
        out[key("pg_sessions_count", {"application": s["app"], "dbuser": s["usr"], "state": s["state"], "wait": s["wait"],
                                      "source": "db"})] = s["n"]
    return out


def scrape() -> dict[str, float]:
    series: dict[str, float] = {}
    for source, port in SOURCES.items():
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=3) as r:
                series.update(parse_text(r.read().decode(errors="replace"), source))
            series[key("up", {"source": source})] = 1
        except OSError:
            series[key("up", {"source": source})] = 0
    try:
        series.update(scrape_db())
        series[key("up", {"source": "db"})] = 1
    except (stack.StackError, OSError, ValueError, KeyError):
        series[key("up", {"source": "db"})] = 0
    return series


def collect_forever(stop) -> None:
    """The supervisor's monitor thread."""
    last_prune = time.time()
    while not stop.is_set():
        started = time.time()
        sample = {"t": round(started, 3), "s": scrape()}
        with open(FILE, "a") as f:
            f.write(json.dumps(sample, separators=(",", ":")) + "\n")
        if started - last_prune > 300:
            prune()
            last_prune = started
        stop.wait(max(0.5, INTERVAL - (time.time() - started)))


def prune() -> None:
    cutoff = time.time() - KEEP_SECONDS
    keep = [l for l in FILE.read_text().splitlines() if l and json.loads(l)["t"] >= cutoff] if FILE.exists() else []
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text("".join(l + "\n" for l in keep))
    os.replace(tmp, FILE)


# --- reading ---------------------------------------------------------------------------------------

def load(seconds: float, path: Path = FILE) -> list[dict]:
    """The samples of the last `seconds`, oldest first."""
    if not path.exists():
        return []
    cutoff = time.time() - seconds
    out = []
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        # Each sample is a few tens of KB: read only the end of the file.
        f.seek(max(0, size - int(seconds / INTERVAL + 4) * 80_000))
        for raw in f.read().splitlines():
            try:
                s = json.loads(raw)
            except ValueError:
                continue  # the first, partial line
            if s["t"] >= cutoff:
                out.append(s)
    return out


def _match(labels: dict[str, str], want: dict[str, str] | None) -> bool:
    for k, pat in (want or {}).items():
        v = labels.get(k, "")
        if pat.startswith("!~"):
            if re.fullmatch(pat[2:], v):
                return False
        elif pat.startswith("~"):
            if not re.fullmatch(pat[1:], v):
                return False
        elif pat.startswith("!"):
            if v == pat[1:]:
                return False
        elif v != pat:
            return False
    return True


def select(sample: dict, name: str, labels: dict | None = None) -> dict[str, float]:
    out = {}
    for k, v in sample["s"].items():
        if k.startswith(name + "{"):
            n, ls = parse_key(k)
            if n == name and _match(ls, labels):
                out[k] = v
    return out


AGG = {"sum": sum, "max": max, "min": min}


def value(name: str, labels: dict | None = None, agg: str = "max", samples: list[dict] | None = None) -> float | None:
    """The latest value (of all matching series, aggregated), or None if there's no such series."""
    samples = samples if samples is not None else load(20)
    for s in reversed(samples):
        got = select(s, name, labels)
        if got:
            return AGG[agg](got.values())
    return None


def increase(name: str, labels: dict | None, window: float, samples: list[dict] | None = None) -> dict[str, tuple[float, float]]:
    """{series: (increase over the window, seconds covered)}, allowing for counters that restart from 0."""
    samples = samples if samples is not None else load(window + 10)
    end = samples[-1]["t"] if samples else time.time()
    within = [s for s in samples if s["t"] >= end - window]
    first: dict[str, tuple[float, float]] = {}
    total: dict[str, float] = {}
    last: dict[str, tuple[float, float]] = {}
    for s in within:
        for k, v in select(s, name, labels).items():
            if k not in first:
                first[k] = (s["t"], v)
                total[k] = 0.0
            else:
                prev = last[k][1]
                total[k] += v - prev if v >= prev else v  # a restart starts its counters from 0
            last[k] = (s["t"], v)
    return {k: (total[k], last[k][0] - first[k][0]) for k in first}


def rate(name: str, labels: dict | None = None, window: float = 60, agg: str = "sum", samples: list[dict] | None = None) -> float:
    """Per-second rate of a counter over the window; 0 when there's nothing to compare."""
    parts = [inc / span for inc, span in increase(name, labels, window, samples).values() if span > 0]
    return AGG[agg](parts) if parts else 0.0


def changes(name: str, labels: dict | None = None, window: float = 180, samples: list[dict] | None = None) -> int:
    """How many times a gauge changed value over the window (e.g. a start time: restarts)."""
    samples = samples if samples is not None else load(window + 10)
    end = samples[-1]["t"] if samples else time.time()
    seen, n = None, 0
    for s in samples:
        if s["t"] < end - window:
            continue
        got = select(s, name, labels)
        if not got:
            continue
        v = max(got.values())
        if seen is not None and v != seen:
            n += 1
        seen = v
    return n


def quantile(q: float, name: str, labels: dict | None = None, window: float = 60, samples: list[dict] | None = None) -> float | None:
    """A quantile of a histogram (name without _bucket) over the window, interpolated like Prometheus does."""
    incs = increase(name + "_bucket", labels, window, samples)
    buckets: dict[float, float] = {}
    for k, (inc, _) in incs.items():
        le = parse_key(k)[1].get("le", "+Inf")
        b = float("inf") if le == "+Inf" else float(le)
        buckets[b] = buckets.get(b, 0.0) + inc
    if not buckets or buckets.get(float("inf"), 0) <= 0:
        return None
    total = buckets[float("inf")]
    rank, prev_b, prev_c = q * total, 0.0, 0.0
    for b in sorted(buckets):
        c = buckets[b]
        if c >= rank:
            if b == float("inf"):
                return prev_b
            return prev_b + (b - prev_b) * ((rank - prev_c) / (c - prev_c) if c > prev_c else 0)
        prev_b, prev_c = b, c
    return prev_b


def evaluate(check: dict, samples: list[dict] | None = None) -> float | None:
    """A check from a scenario's verify block: {"fn": "rate"|"value"|"changes"|"quantile", "metric", "labels"?,
    "window"?, "agg"?, "q"?}. Missing series count as 0 for rate and changes."""
    fn, m, labels, window = check["fn"], check["metric"], check.get("labels"), float(check.get("window", 15))
    if fn == "rate":
        return rate(m, labels, window, check.get("agg", "sum"), samples)
    if fn == "value":
        return value(m, labels, check.get("agg", "max"), samples)
    if fn == "changes":
        return changes(m, labels, window, samples)
    if fn == "quantile":
        return quantile(float(check["q"]), m, labels, window, samples)
    raise ValueError(f"unknown fn {fn!r}")
