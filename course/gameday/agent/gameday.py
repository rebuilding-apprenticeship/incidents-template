"""The game-day runner (python run.py gameday-*). Run from the repository root:

    python -m gameday.agent.gameday up --lang py     build tally's versions, start the stack, seed data
    python -m gameday.agent.gameday down [--wipe]
    python -m gameday.agent.gameday arm <token>      start a scenario: injection at a time only the facilitator knows
    python -m gameday.agent.gameday status
    python -m gameday.agent.gameday hint <token>     show a hint the facilitator released
    python -m gameday.agent.gameday act <token>      carry out a stakeholder action the facilitator released
    python -m gameday.agent.gameday reset            stand down: stop the scenario, restore the baseline
    python -m gameday.agent.gameday record <EX>      copy the run record into <EX>/run-record.json
    python -m gameday.agent.gameday try <file.json>  run your own scenario file now (INC-06), then reset

The runner never prints what a scenario does. Its log (course/gameday/state/agent.log) says "step 2 of 3
done", not which step.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import faults, sealing, stack

RECORD = stack.REPO / ".gameday" / "record.json"
PIDFILE = stack.STATE / "agent.pid"
ARMED = stack.STATE / "armed.token"
LOG = stack.STATE / "agent.log"


def log(msg: str) -> None:
    with open(LOG, "a") as f:
        f.write(f"{stack.iso(stack.now())} {msg}\n")


def write_record(rec: dict) -> None:
    RECORD.parent.mkdir(parents=True, exist_ok=True)
    RECORD.write_text(json.dumps(rec, indent=1) + "\n")


def read_record() -> dict:
    try:
        return json.loads(RECORD.read_text())
    except (OSError, ValueError):
        return {}


def running_pid() -> int | None:
    try:
        pid = int(PIDFILE.read_text())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


# --- up / down -------------------------------------------------------------------------------------

def start_supervisor() -> None:
    if stack.running():
        return
    log = open(stack.LOGS / "supervisor.log", "a")
    subprocess.Popen([sys.executable, "-m", "gameday.agent.supervisor"], cwd=stack.COURSE, stdin=subprocess.DEVNULL,
                     stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    deadline = time.time() + 10
    while not stack.running():
        if time.time() > deadline:
            raise stack.StackError(f"the supervisor didn't start. Look at {stack.LOGS / 'supervisor.log'}")
        time.sleep(0.2)


def wait_postgres(timeout: float = 60) -> None:
    deadline = time.time() + timeout
    while True:
        try:
            stack.psql("SELECT 1", app="gameday-up", timeout=5, db="postgres")
            return
        except (stack.StackError, subprocess.TimeoutExpired):
            if time.time() > deadline:
                raise stack.StackError("Postgres didn't start. Look at: python run.py ops logs postgres") from None
            time.sleep(0.5)


def up(lang: str) -> int:
    if lang not in ("py", "ts"):
        raise stack.StackError("--variant must be py or ts")
    if lang == "py" and not stack.tally_python().exists():
        raise stack.StackError("tally's Python environment isn't installed. Run: python run.py setup")
    if lang == "ts" and not (stack.COURSE / "tally" / "ts" / "node_modules").exists():
        raise stack.StackError("tally's TypeScript dependencies aren't installed. Run: python run.py setup (needs Node 22+)")
    for name in ("postgres", "initdb", "psql"):
        stack.pg_bin(name)
    stack.redis_bin()
    if stack.running() and stack.stack_env().get("TALLY_LANG") not in (None, lang):
        print(f"Switching the stack from {stack.stack_env()['TALLY_LANG']} to {lang}…")
        stack.set_stack_env(TALLY_LANG=lang)
    stack.init_state(lang)
    for v in stack.VERSIONS:
        stack.build(lang, v)
    stack.mount_logvol()
    fresh = not (stack.PGDATA / "PG_VERSION").exists()
    if fresh:
        print("Creating tally's database (once)…")
        r = subprocess.run([stack.pg_bin("initdb"), "-D", str(stack.PGDATA), "-U", "tally", "--auth=trust", "-E", "UTF8",
                            "--locale=C"], capture_output=True, text=True)
        if r.returncode != 0:
            raise stack.StackError(f"initdb failed: {(r.stderr or r.stdout).strip()[-400:]}")
    print("Starting the stack…")
    stack.set_enabled(["postgres", "redis", "deps"] if fresh else list(stack.SERVICES))
    start_supervisor()
    wait_postgres()
    if fresh:
        stack.psql("CREATE DATABASE tally", app="gameday-up", db="postgres", check=False)
        stack.set_enabled(["postgres", "redis", "deps", "tally"])  # tally creates its tables when it starts
    if not stack.healthy(120):
        raise stack.StackError("tally didn't become healthy. Look at: python run.py ops logs tally")
    print("Seeding data (once; a minute or two the first time)…")
    r = subprocess.run([stack.psql_bin(), "-h", "127.0.0.1", "-p", str(stack.PORTS["postgres"]), "-U", "tally", "-d", "tally",
                        "-X", "-q", "-v", "merchant_payments=1200000", "-f", str(stack.GAMEDAY / "postgres" / "seed.sql")],
                       capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise stack.StackError(f"seeding failed: {(r.stderr or r.stdout).strip()[-400:]}")
    if "seeded" in r.stdout and "already" not in r.stdout:
        stack.changelog("platform", "game-day stack created")
    stack.set_enabled(list(stack.SERVICES))
    stack.apply_tally()
    try:  # merchants' balances are expensive cold; fill the cache once so the first minutes are calm
        stack.tally("POST", "/admin/cache/warm", timeout=300)
    except OSError:
        pass
    print("Ready.")
    print(f"  tally       {stack.TALLY_URL}  (tokens in course/gameday/config/tokens.json)")
    print("  dashboard   python run.py status        (python run.py status --watch keeps it on screen)")
    print("  toolbox     python run.py ops help")
    return 0


def down(wipe: bool) -> int:
    stop_agent()
    pid = stack.supervisor_pid()
    if pid:
        os.kill(pid, signal.SIGTERM)
        deadline = time.time() + 40
        while stack.running() and time.time() < deadline:
            time.sleep(0.3)
    stack.unmount_logvol()
    if wipe:
        import shutil
        shutil.rmtree(stack.STATE, ignore_errors=True)
        RECORD.unlink(missing_ok=True)
    print("Stopped." + (" Data removed." if wipe else " Data kept (python run.py gameday-down --wipe removes it)."))
    return 0


# --- arm / run / reset ------------------------------------------------------------------------------

def stop_agent() -> None:
    pid = running_pid()
    if pid:
        try:
            os.killpg(pid, signal.SIGTERM)
        except OSError:
            os.kill(pid, signal.SIGTERM)
    PIDFILE.unlink(missing_ok=True)


def arm(token: str) -> int:
    stack.ensure_state()
    spec = sealing.unseal(token)
    if spec.get("kind") != "scenario":
        raise stack.StackError("that token isn't a scenario. Hints go to: python run.py hint <token>; actions to: python run.py act <token>")
    if running_pid():
        raise stack.StackError("a game day is already running. Stand it down first: python run.py reset")
    if not stack.healthy(5):
        raise stack.StackError("the stack isn't up or isn't healthy. Run: python run.py gameday-up --variant py (or ts) and wait for Ready.")
    ARMED.write_text(token.strip() + "\n")
    LOG.write_text("")
    write_record({"token_id": sealing.token_id(token), "armed_at": stack.iso(stack.now()), "injected_at": None, "reset_at": None})
    proc = subprocess.Popen([sys.executable, "-m", "gameday.agent.gameday", "_run"], cwd=stack.COURSE,
                            stdout=open(LOG, "a"), stderr=subprocess.STDOUT, start_new_session=True)
    PIDFILE.write_text(str(proc.pid))
    print(f"Armed (token {sealing.token_id(token)}). Something will happen; nobody will tell you when.")
    print("Write down what normal looks like now (python run.py status). Stand down with: python run.py reset")
    return 0


def _run() -> int:
    """The background runner: setup now, then the injection schedule."""
    spec = sealing.unseal(ARMED.read_text())
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    armed = stack.now()
    steps = spec.get("setup", [])
    for i, step in enumerate(steps, 1):
        faults.run_step(step)
        log(f"setup {i} of {len(steps)} done")
    start = armed + timedelta(seconds=float(spec.get("delay_seconds", 0)))
    schedule = sorted(spec.get("inject", []), key=lambda s: float(s.get("at", 0)))
    for i, step in enumerate(schedule, 1):
        when = start + timedelta(seconds=float(step.get("at", 0)))
        while (wait := (when - stack.now()).total_seconds()) > 0:
            time.sleep(min(wait, 1.0))
        if i == 1:
            rec = read_record()
            rec["sealed"] = sealing.seal({"injected_at": stack.iso(stack.now())})
            write_record(rec)
        try:
            faults.run_step(step)
            log(f"step {i} of {len(schedule)} done")
        except Exception as e:
            log(f"step {i} of {len(schedule)} FAILED ({type(e).__name__}); tell the facilitator")
    log("schedule complete")
    return 0


def reset() -> int:
    stack.ensure_state()
    spec = None
    if ARMED.exists():
        try:
            spec = sealing.unseal(ARMED.read_text())
        except sealing.BadToken:
            pass
    stop_agent()
    print("Standing down. Restoring the baseline…")
    problems = []
    for step in (spec or {}).get("restore", []):
        try:
            faults.run_step(step)
        except Exception as e:
            problems.append(f"scenario restore: {e}")
    problems += faults.reset_all()
    rec = read_record()
    if rec:
        if "sealed" in rec:
            rec.update(sealing.unseal(rec.pop("sealed")))
        rec["reset_at"] = stack.iso(stack.now())
        if spec and spec.get("median_mitigate_minutes"):
            rec["median_mitigate_minutes"] = spec["median_mitigate_minutes"]
        write_record(rec)
    ARMED.unlink(missing_ok=True)
    if problems:
        print("Reset finished with problems:\n  " + "\n  ".join(problems))
        return 1
    ok = stack.healthy(30)
    print("Back to baseline." if ok else "Reset done, but tally isn't answering /healthz yet. Check python run.py ops status.")
    if rec.get("injected_at"):
        print(f"Injection was at {rec['injected_at']} (in {RECORD.relative_to(stack.REPO)}).")
    return 0 if ok else 1


def status() -> int:
    rec = read_record()
    pid = running_pid()
    if pid:
        print(f"Game day running (token {rec.get('token_id')}, armed {rec.get('armed_at')}).")
    elif ARMED.exists():
        print("A scenario is armed but its runner has stopped. Stand down with python run.py reset.")
    else:
        print("No game day running.")
    if LOG.exists() and LOG.read_text().strip():
        print("Runner log:\n  " + "\n  ".join(LOG.read_text().strip().splitlines()[-5:]))
    return 0


def hint(token: str) -> int:
    spec = sealing.unseal(token)
    if spec.get("kind") != "hint":
        raise stack.StackError("that token isn't a hint")
    print(spec["text"])
    return 0


def act(token: str) -> int:
    """A stakeholder action played by the facilitator, e.g. another team pausing their job."""
    spec = sealing.unseal(token)
    if spec.get("kind") != "action":
        raise stack.StackError("that token isn't an action")
    for step in spec.get("steps", []):
        faults.run_step(step)
    print(spec.get("say", "Done."))
    return 0


def record(ex: str) -> int:
    rec = read_record()
    if not rec:
        raise stack.StackError("no run record yet. It's written when you arm a game day (python run.py gameday <token>).")
    if "sealed" in rec:
        raise stack.StackError("the game day hasn't been stood down yet. Run python run.py reset first.")
    dest = stack.REPO / ex.rstrip("/") / "run-record.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(rec, indent=1) + "\n")
    print(f"Wrote {dest.relative_to(stack.REPO)}")
    return 0


def seal_file(path: str, window: int) -> int:
    """INC-06: as the facilitator, seal your scenario into a token for the host (and its hints)."""
    import random
    spec = json.loads(Path(path).read_text())
    delay = random.randint(60, max(60, window))
    token = sealing.seal({"kind": "scenario", "id": spec.get("id"), "delay_seconds": delay, "setup": spec.get("setup", []),
                          "inject": spec.get("inject", []), "restore": spec.get("restore", [])})
    print(f"Token for the host (python run.py gameday <token>):\n\n{token}\n")
    print(f"Injection: {delay} s after the host arms it. Keep that to yourself.")
    for n, h in enumerate(spec.get("hints", []), 1):
        print(f"\nHint {n}: {sealing.seal({'kind': 'hint', 'text': h})}")
    return 0


def try_file(path: str) -> int:
    """INC-06: run your own scenario now, then reset, so you can see it is reversible."""
    spec = json.loads(Path(path).read_text())
    spec.update({"kind": "scenario", "delay_seconds": 0})
    token = sealing.seal(spec)
    arm(token)
    print("Running your scenario now. Watch python run.py status --watch; python run.py reset when you've seen enough.")
    return 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="gameday")
    sub = p.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("up")
    u.add_argument("--lang", default="py")
    d = sub.add_parser("down")
    d.add_argument("--wipe", action="store_true")
    for name in ("arm", "hint", "act"):
        sub.add_parser(name).add_argument("token")
    sub.add_parser("_run")
    sub.add_parser("reset")
    sub.add_parser("status")
    sub.add_parser("record").add_argument("ex")
    sub.add_parser("try").add_argument("file")
    sf = sub.add_parser("seal")
    sf.add_argument("file")
    sf.add_argument("--window", type=int, default=600)
    a = p.parse_args(argv)
    try:
        if a.cmd == "up":
            return up(a.lang)
        if a.cmd == "down":
            return down(a.wipe)
        if a.cmd in ("arm", "hint", "act"):
            return {"arm": arm, "hint": hint, "act": act}[a.cmd](a.token)
        if a.cmd == "_run":
            return _run()
        if a.cmd == "record":
            return record(a.ex)
        if a.cmd == "try":
            return try_file(a.file)
        if a.cmd == "seal":
            return seal_file(a.file, a.window)
        return {"reset": reset, "status": status}[a.cmd]()
    except (stack.StackError, sealing.BadToken) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
