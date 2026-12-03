"""The fault injector: the primitives a scenario is made of, and the reset that undoes them all.

A scenario is JSON: {"setup": [step], "inject": [step], "restore": [step]}, where a step is
{"do": <primitive>, "args": {...}, "at": <seconds after injection, inject only>}. The menu below
is public on purpose: knowing that a fault injector *can* fill a disk tells you nothing about
which game day you'll get. Scenario files themselves stay with the facilitator.

| Primitive | Args | Undo |
|---|---|---|
| config | set {KEY: VALUE} | config_reset |
| config_reset | | |
| deploy | version, by?, flush_cache? (default true: the deploy script clears the cache) | deploy |
| restart / kill | service (postgres, redis, deps, tally, worker, loadgen) | |
| fill_disk / free_disk | leave_mb (tally's log volume) | each other |
| sql | sql, app_name, user? (tally), background? (keep the session open), loop? (run it again and again), pause? | sql_terminate |
| sql_terminate | app_names | |
| redis | command [..] | |
| job | name, state on/off, rate? | job off |
| traffic | multiplier, op? (one kind of traffic) | traffic {multiplier: 1} |
| fx | service_ms?, concurrency? (the FX provider's capacity; {} = normal) | fx {} |
| hooks | slow? [owners], delay_ms? (those partners' webhook receivers answer slowly; {} = normal) | hooks {} |
| changelog | who, what, minutes_ago? | |
"""

from __future__ import annotations

import json
import os
import signal
import subprocess

from . import stack

SYSTEM_APPS = ("tally-api", "tally-worker", "gameday-monitor")
FILL_FILE = "audit.log.1"
JOBS = stack.STATE / "jobs.pids"  # the other teams' database sessions this module started


def config(set: dict):
    stack.set_config({k: str(v) for k, v in set.items()})


def config_reset():
    stack.reset_config()
    stack.apply_tally()


def deploy(version: str, flush_cache: bool = True, by: str = "deploy-bot"):
    stack.deploy(version, by=by, flush_cache=flush_cache, say=lambda *_: None)


def restart(service: str):
    import time
    t = time.time()
    stack.control(service, "restart")
    if not stack.wait_started(service, t, 60):
        raise stack.StackError(f"{service} didn't come back within 60 s")


def kill(service: str):
    stack.kill(service, signal.SIGKILL)


def fill_disk(leave_mb: float = 0.5):
    if not stack.logvol_mounted():
        raise stack.StackError("tally's log volume isn't a RAM disk on this machine, so it can't be filled safely. "
                               "Host this game day in a codespace.")
    st = os.statvfs(stack.LOGVOL)
    left = max(0, st.f_bavail * st.f_frsize - int(leave_mb * 2**20))
    chunk = b"\0" * 2**20
    with open(stack.LOGVOL / FILL_FILE, "ab") as f:
        while left > 0:
            try:
                left -= f.write(chunk[:min(len(chunk), left)])
            except OSError:
                break


def free_disk():
    (stack.LOGVOL / FILL_FILE).unlink(missing_ok=True)


def sql(sql: str, app_name: str = "psql", user: str = "tally", background: bool = False, loop: bool = False, pause: float = 0.2):
    if not background and not loop:
        stack.psql(sql, user=user, app=app_name)
        return
    # Another team's session, as a process of its own that outlives the runner. sql_terminate stops
    # exactly these processes (by process group), never anything inside the Postgres server.
    psql = [stack.psql_bin(), "-h", "127.0.0.1", "-p", str(stack.PORTS["postgres"]), "-U", user, "-d", "tally", "-X", "-q"]
    quoted = " ".join("'" + a.replace("'", "'\\''") + "'" for a in psql)
    if loop:
        script = f'while true; do {quoted} -c "$GD_SQL" >/dev/null 2>&1; sleep {float(pause)}; done'
    else:  # hold the session open after running the SQL (e.g. a transaction left open)
        script = f'(printf "%s\\n" "$GD_SQL"; sleep 86400) | {quoted} >/dev/null 2>&1'
    p = subprocess.Popen(["sh", "-c", script], env={**os.environ, "PGAPPNAME": app_name, "GD_SQL": sql},
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    with open(JOBS, "a") as f:
        f.write(f"{p.pid}\n")


def sql_terminate(app_names: list[str] | None = None):
    if JOBS.exists():
        for line in JOBS.read_text().split():
            try:
                os.killpg(int(line), signal.SIGTERM)
            except (OSError, ValueError):
                pass
        JOBS.unlink(missing_ok=True)
    if app_names:
        names = ",".join("'" + a.replace("'", "''") + "'" for a in app_names)
        where = f"application_name IN ({names})"
    else:
        names = ",".join(f"'{a}'" for a in SYSTEM_APPS)
        where = f"application_name NOT IN ({names})"
    stack.psql(f"SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity WHERE {where} AND state IS NOT NULL "
               "AND backend_type = 'client backend' AND pid <> pg_backend_pid()", app="gameday-reset", check=False)


def redis(command: list[str]):
    stack.redis_cli(*[str(c) for c in command])


def job(name: str, state: str, rate: float | None = None):
    data = stack.loadgen()
    entry = data.setdefault("jobs", {}).setdefault(name, {})
    entry["state"] = state
    if rate is not None:
        entry["rate"] = rate
    stack.write_loadgen(data)


def traffic(multiplier: float, op: str | None = None):
    """All traffic, or one kind (balance, merchant_balance, transfer, statement, quote)."""
    data = stack.loadgen()
    if op:
        data.setdefault("ops", {})[op] = float(multiplier)
    else:
        data["multiplier"] = float(multiplier)
        data["ops"] = {}
    stack.write_loadgen(data)


def fx(**settings):
    body = {k: v for k, v in settings.items() if k in ("service_ms", "concurrency")}
    status, data = stack.http("POST", f"http://127.0.0.1:{stack.PORTS['fx']}/admin/config", body)
    if status >= 300:
        raise stack.StackError(f"the FX provider refused the change: {status} {data}")


def hooks(**settings):
    body = {k: v for k, v in settings.items() if k in ("slow", "delay_ms")}
    status, data = stack.http("POST", f"http://127.0.0.1:{stack.PORTS['hooks']}/admin/config", body)
    if status >= 300:
        raise stack.StackError(f"the webhook receivers refused the change: {status} {data}")


def changelog(who: str, what: str, minutes_ago: float = 0):
    stack.changelog(who, what, minutes_ago)


PRIMITIVES = {f.__name__: f for f in (config, config_reset, deploy, restart, kill, fill_disk, free_disk, sql, sql_terminate,
                                      redis, job, traffic, fx, hooks, changelog)}


def run_step(step: dict) -> None:
    name = step.get("do")
    if name not in PRIMITIVES:
        raise stack.StackError(f"unknown primitive {name!r}. Known: {', '.join(sorted(PRIMITIVES))}")
    PRIMITIVES[name](**step.get("args", {}))


def reset_all(say=print) -> list[str]:
    """Put the stack back to its baseline, whatever a scenario (or the team) did. Returns problems."""
    problems = []

    def attempt(label, fn, *a, **k):
        try:
            fn(*a, **k)
            say(f"reset: {label}")
        except Exception as e:  # keep going: a reset that stops halfway is worse
            problems.append(f"{label}: {e}")
            say(f"reset: {label} FAILED: {e}")

    attempt("FX provider at normal capacity", fx)
    attempt("partners' webhook receivers at normal speed", hooks)
    attempt("traffic and jobs back to normal", stack.write_loadgen, json.loads(json.dumps(stack.LOADGEN_BASELINE)))
    attempt("other database sessions ended", sql_terminate)
    attempt("other teams' database users can log in", stack.psql, "ALTER ROLE reporting LOGIN; ALTER ROLE analyst LOGIN", "tally", "gameday-reset")

    def baseline_tally():
        stack.reset_config()
        stack.set_stack_env(TALLY_VERSION=stack.BASELINE_VERSION)
        stack.apply_tally()

    attempt("tally at 1.1.0 with the baseline configuration", baseline_tally)
    attempt("log volume space freed", free_disk)
    attempt("cache warmed", lambda: stack.tally("POST", "/admin/cache/warm", timeout=300))
    return problems
