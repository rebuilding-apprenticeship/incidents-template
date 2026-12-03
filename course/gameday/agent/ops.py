"""python run.py ops: the operations toolbox for the game-day stack. These are the levers an
on-call engineer for tally has. Everything that changes something is recorded in the change log
(python run.py ops changes).

    ops status                         services, health, restarts, version
    ops logs <service> [N]             the last N log lines (default 100): tally, worker, postgres, redis, loadgen, deps
    ops logs <service> --grep TEXT     only the lines containing TEXT
    ops changes [N]                    what changed recently: deploys, configuration, jobs
    ops versions                       what can be deployed (course/tally/releases/CHANGELOG.md)
    ops deploy <version>               deploy a version of tally (the deploy script: stack.deploy in course/gameday/agent/stack.py)
    ops rollback                       deploy the version that ran before the last deploy
    ops restart <service>              restart a service
    ops config                         show tally's configuration
    ops config set KEY=VALUE …         change it (tally and the worker restart)
    ops config unset KEY …
    ops jobs                           scheduled jobs that call tally
    ops jobs set <name> on|off
    ops psql ["SQL"]                   a psql shell on tally's database, or run one statement
    ops db                             who is connected to the database, what they're doing, who waits for whom
    ops redis <command …>              run a Redis command
    ops cache warm                     recompute recently missed balances, one at a time
    ops disk                           space on tally's log volume
    ops metric <name> [label=value …]  a metric's current values and rates (python run.py status shows the main ones)
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

from . import metrics, stack


def ago(seconds: float) -> str:
    seconds = int(seconds)
    return f"{seconds}s" if seconds < 90 else f"{seconds // 60}m" if seconds < 5400 else f"{seconds // 3600}h{seconds % 3600 // 60:02d}m"


def status() -> int:
    svcs = stack.services()
    print(f"{'service':<10} {'state':<11} {'restarts':<9} {'up for':<8} pid")
    for name in stack.SERVICES:
        s = svcs.get(name, {})
        up = ago(time.time() - s["started_at"]) if s.get("state") == "running" and s.get("started_at") else "-"
        print(f"{name:<10} {s.get('state', 'stopped'):<11} {s.get('restarts', 0):<9} {up:<8} {s.get('pid') or '-'}")
    env = stack.stack_env()
    health = "healthy" if stack.healthy(2) else "NOT answering /healthz"
    print(f"\ntally {env.get('TALLY_VERSION')} ({'Python' if env.get('TALLY_LANG') == 'py' else 'TypeScript'}), {health}")
    return 0


def logs(args: list[str]) -> int:
    if not args:
        print("Usage: python run.py ops logs <service> [N] [--grep TEXT]")
        return 1
    service, rest = args[0], args[1:]
    grep = None
    if "--grep" in rest:
        i = rest.index("--grep")
        grep, rest = " ".join(rest[i + 1:]), rest[:i]
    n = int(rest[0]) if rest and rest[0].isdigit() else 100
    if service not in stack.SERVICES:
        print(f"No service {service!r}. Services: {', '.join(stack.SERVICES)}")
        return 1
    lines = []
    for p in (stack.LOGS / f"{service}.log.1", stack.LOGS / f"{service}.log"):
        if p.exists():
            lines += p.read_text(errors="replace").splitlines()
    if grep:
        lines = [l for l in lines if grep.lower() in l.lower()]
    print("\n".join(lines[-n:]) if lines else "(no log lines)")
    return 0


def changes(n: str = "30") -> int:
    rows = stack.changes()[-int(n):]
    if not rows:
        print("No changes recorded.")
    for at, who, what in rows:
        print(f"{at}  {who:<28} {what}")
    return 0


def versions() -> int:
    print((stack.COURSE / "tally" / "releases" / "CHANGELOG.md").read_text())
    print(f"Running: {stack.version()}")
    return 0


def deploy(version: str) -> int:
    stack.deploy(version, by=stack.who())
    print(f"Deployed tally {version}.")
    return 0


def rollback() -> int:
    prev = stack.previous_version()
    if not prev:
        print("Nothing to roll back to: no deploy since the stack was created.")
        return 1
    return deploy(prev)


def restart(service: str) -> int:
    if service not in stack.SERVICES:
        print(f"Restart one of: {', '.join(stack.SERVICES)}")
        return 1
    t = time.time()
    stack.control(service, "restart")
    if not stack.wait_started(service, t, 60):
        print(f"{service} hasn't come back yet. Look at: python run.py ops logs {service}")
        return 1
    stack.changelog(stack.who(), f"restarted {service}")
    print(f"Restarted {service}.")
    return 0


def config(args: list[str]) -> int:
    if not args or args[0] == "get":
        for k, v in stack.config().items():
            print(f"{k}={v}")
        return 0
    if args[0] == "set" and len(args) > 1 and all("=" in a for a in args[1:]):
        values = dict(a.split("=", 1) for a in args[1:])
        stack.set_config(values)
        stack.changelog(stack.who(), "config " + ", ".join(f"{k}={v}" for k, v in values.items()))
        print("Applied; tally and the worker restarted.")
        return 0
    if args[0] == "unset" and len(args) > 1:
        stack.set_config({k: None for k in args[1:]})
        stack.changelog(stack.who(), "config unset " + ", ".join(args[1:]))
        print("Applied; tally and the worker restarted.")
        return 0
    print("Usage: python run.py ops config [get] | set KEY=VALUE … | unset KEY …")
    return 1


def jobs(args: list[str]) -> int:
    data = stack.loadgen()
    if not args:
        print("Scheduled jobs that call tally:")
        for name, j in data.get("jobs", {}).items():
            print(f"  {name:<16} {j.get('state', 'off'):<4} {j.get('rate', '?')} calls/s")
        return 0
    if args[0] == "set" and len(args) == 3 and args[2] in ("on", "off"):
        if args[1] not in data.get("jobs", {}):
            print(f"No job called {args[1]}.")
            return 1
        data["jobs"][args[1]]["state"] = args[2]
        stack.write_loadgen(data)
        stack.changelog(stack.who(), f"job {args[1]} {args[2]}")
        print(f"Job {args[1]} is {args[2]} (takes effect within 2 s).")
        return 0
    print("Usage: python run.py ops jobs | jobs set <name> on|off")
    return 1


def psql(args: list[str]) -> int:
    cmd = [stack.psql_bin(), "-h", "127.0.0.1", "-p", str(stack.PORTS["postgres"]), "-U", "tally", "-d", "tally"]
    if args:
        cmd += ["-c", " ".join(args)]
    return subprocess.call(cmd, env={**os.environ, "PGAPPNAME": "psql-oncall"})


DB_SESSIONS = """SELECT pid, usename AS "user", application_name AS app, state, wait_event_type AS waiting_on,
  coalesce(to_char(now() - xact_start, 'HH24:MI:SS'), '') AS in_transaction, left(regexp_replace(query, '\\s+', ' ', 'g'), 70) AS query
FROM pg_stat_activity WHERE datname = 'tally' AND pid <> pg_backend_pid()
ORDER BY xact_start NULLS LAST, application_name"""
DB_BLOCKING = """SELECT w.pid AS waiting_pid, w.application_name AS waiting_app, b.pid AS blocking_pid, b.application_name AS blocking_app,
  to_char(now() - b.xact_start, 'HH24:MI:SS') AS blocker_in_transaction
FROM pg_stat_activity w CROSS JOIN LATERAL unnest(pg_blocking_pids(w.pid)) AS bp(pid) JOIN pg_stat_activity b ON b.pid = bp.pid
WHERE w.datname = 'tally'"""


def db() -> int:
    for title, sql in (("Sessions on tally's database", DB_SESSIONS), ("Who waits for whom", DB_BLOCKING)):
        print(f"== {title}")
        r = subprocess.run([stack.psql_bin(), "-h", "127.0.0.1", "-p", str(stack.PORTS["postgres"]), "-U", "tally", "-d", "tally",
                            "-X", "-P", "pager=off", "-c", sql], capture_output=True, text=True,
                           env={**os.environ, "PGAPPNAME": "psql-oncall"})
        print((r.stdout or r.stderr).rstrip() + "\n")
    return 0


def redis(args: list[str]) -> int:
    if not args:
        print("Usage: python run.py ops redis <command …>, e.g. ops redis INFO keyspace")
        return 1
    print(stack.redis_cli(*args))
    if args[0].upper() in ("FLUSHALL", "FLUSHDB", "DEL", "CONFIG"):
        stack.changelog(stack.who(), "redis " + " ".join(args))
    return 0


def cache(args: list[str]) -> int:
    if args != ["warm"]:
        print("Usage: python run.py ops cache warm")
        return 1
    status, body = stack.tally("POST", "/admin/cache/warm", timeout=300)
    print(f"{status} {body}")
    stack.changelog(stack.who(), "cache warm")
    return 0 if status == 200 else 1


def disk() -> int:
    st = os.statvfs(stack.LOGVOL)
    size, free = st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
    print(f"tally's log volume ({stack.LOGVOL.relative_to(stack.REPO)}): {size / 2**20:.1f} MB, {free / 2**20:.2f} MB free "
          f"({100 * free / max(size, 1):.0f}%)" + ("" if stack.logvol_mounted() else "  [an ordinary folder on this machine]"))
    for p in sorted(stack.LOGVOL.iterdir()):
        print(f"  {p.stat().st_size / 2**20:8.2f} MB  {p.name}")
    return 0


def metric(args: list[str]) -> int:
    if not args:
        print("Usage: python run.py ops metric <name> [label=value …], e.g. ops metric tally_http_requests_total route=/transfers")
        return 1
    name, labels = args[0], dict(a.split("=", 1) for a in args[1:] if "=" in a)
    samples = metrics.load(90)
    if not samples:
        print("No metrics yet (they're collected every 5 s while the stack runs).")
        return 1
    latest = metrics.select(samples[-1], name, labels)
    if not latest:
        print(f"No series called {name} matching {labels or 'anything'}.")
        return 1
    incs = metrics.increase(name, labels, 60, samples)
    for k, v in sorted(latest.items()):
        inc, span = incs.get(k, (0, 0))
        per_s = f"   {inc / span:8.2f}/s over the last minute" if span > 0 and name.endswith(("_total", "_count")) else ""
        print(f"{k} {v:g}{per_s}")
    return 0


@stack.main_guard
def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("help", "-h", "--help"):
        print(__doc__)
        return 0
    stack.ensure_state()
    cmd, rest = argv[0], argv[1:]
    table = {
        "status": lambda: status(), "logs": lambda: logs(rest), "changes": lambda: changes(*rest[:1]), "versions": lambda: versions(),
        "deploy": lambda: deploy(rest[0]) if rest else (print("Usage: python run.py ops deploy <version>") or 1),
        "rollback": lambda: rollback(),
        "restart": lambda: restart(rest[0]) if rest else (print("Usage: python run.py ops restart <service>") or 1),
        "config": lambda: config(rest), "jobs": lambda: jobs(rest), "psql": lambda: psql(rest), "db": lambda: db(),
        "redis": lambda: redis(rest), "cache": lambda: cache(rest), "disk": lambda: disk(), "metric": lambda: metric(rest),
    }
    if cmd not in table:
        print(f"No command {cmd!r}. python run.py ops help lists them.")
        return 1
    return table[cmd]()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
