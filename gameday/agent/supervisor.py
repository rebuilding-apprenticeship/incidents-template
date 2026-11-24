"""The supervisor: runs the game-day stack's processes and keeps them running, the job Docker did.

    python -m gameday.agent.supervisor        (python run.py gameday-up starts it in the background)

- Starts each enabled service (stack.service_specs()) and restarts it when it exits, after a short
  pause that doubles each time it crashes again soon (1 s, 2 s, 4 s … up to 15 s). A crash counts
  as a restart in `python run.py ops status`.
- Replaces a service when its spec changes: a deploy, a configuration change.
- Restarts a service cleanly when asked (stack.control: a file in state/control/).
- Writes each service's output, with timestamps, to state/logs/<service>.log.
- Collects metrics every 5 s (agent/metrics.py).
- Reports what it runs in state/services.json.
- On SIGTERM, stops everything (Postgres last) and exits.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

from . import metrics, stack

LOG_LIMIT = 5 * 2**20  # bytes per log file; one older file is kept, like Docker's json-file driver
STOP_TIMEOUT = 10


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Service:
    def __init__(self, name: str):
        self.name = name
        self.proc: subprocess.Popen | None = None
        self.spec: dict | None = None
        self.hash = ""
        self.started_at = 0.0
        self.restarts = 0
        self.backoff = 1.0
        self.next_start = 0.0
        self.last_exit: int | None = None
        self.lock = threading.Lock()

    # output ---------------------------------------------------------------------------------------
    def _pump(self, stream) -> None:
        path = stack.LOGS / f"{self.name}.log"
        for raw in iter(stream.readline, b""):
            line = raw.decode(errors="replace").rstrip("\n")
            with self.lock:
                try:
                    if path.exists() and path.stat().st_size > LOG_LIMIT:
                        os.replace(path, path.with_suffix(".log.1"))
                    with open(path, "a") as f:
                        f.write(f"{stamp()} {line}\n")
                except OSError:
                    pass
        stream.close()

    def note(self, text: str) -> None:
        with self.lock, open(stack.LOGS / f"{self.name}.log", "a") as f:
            f.write(f"{stamp()} [supervisor] {text}\n")

    # lifecycle ------------------------------------------------------------------------------------
    def start(self, spec: dict) -> None:
        self.spec, self.hash = spec, stack.spec_hash(spec)
        env = {**os.environ, **spec["env"]}
        env.pop("VIRTUAL_ENV", None)
        try:
            self.proc = subprocess.Popen(spec["cmd"], cwd=spec["cwd"], env=env, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            self.note(f"couldn't start: {e}")
            self.proc = None
            self.last_exit = -1
            self.next_start = time.time() + self.backoff
            return
        self.started_at = time.time()
        threading.Thread(target=self._pump, args=(self.proc.stdout,), daemon=True).start()

    def stop(self) -> None:
        if not self.proc or self.proc.poll() is not None:
            self.proc = None
            return
        sig = getattr(signal, (self.spec or {}).get("stop", "SIGTERM"))
        try:
            self.proc.send_signal(sig)
            self.proc.wait(STOP_TIMEOUT)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(5)
        except OSError:
            pass
        self.proc = None

    def state(self) -> str:
        if self.proc and self.proc.poll() is None:
            return "running"
        return "restarting" if self.spec else "stopped"

    def report(self) -> dict:
        return {"pid": self.proc.pid if self.proc and self.proc.poll() is None else None, "state": self.state(),
                "started_at": self.started_at, "restarts": self.restarts, "spec": self.hash, "last_exit": self.last_exit}


def write_report(svcs: dict[str, Service]) -> None:
    tmp = stack.STATE / "services.json.tmp"
    tmp.write_text(json.dumps({n: s.report() for n, s in svcs.items()}, indent=1) + "\n")
    os.replace(tmp, stack.STATE / "services.json")


def main() -> int:
    stack.STATE.mkdir(parents=True, exist_ok=True)
    stack.LOGS.mkdir(parents=True, exist_ok=True)
    stack.CONTROL.mkdir(parents=True, exist_ok=True)
    if stack.supervisor_pid() and stack.supervisor_pid() != os.getpid():
        print("the supervisor is already running", file=sys.stderr)
        return 1
    (stack.STATE / "supervisor.pid").write_text(str(os.getpid()))
    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    signal.signal(signal.SIGINT, lambda *_: stopping.set())
    svcs = {n: Service(n) for n in stack.SERVICES}
    threading.Thread(target=metrics.collect_forever, args=(stopping,), daemon=True).start()
    try:
        while not stopping.is_set():
            try:
                specs = stack.service_specs()
            except stack.StackError as e:
                print(f"supervisor: {e}", flush=True)
                specs = {}
            want = stack.enabled()
            for name in stack.SERVICES:  # in start order: Postgres first
                s, spec = svcs[name], specs.get(name)
                if name not in want or spec is None:
                    if s.proc:
                        s.stop()
                        s.spec, s.hash = None, ""
                    continue
                ctl = stack.CONTROL / f"{name}.restart"
                if ctl.exists():
                    ctl.unlink(missing_ok=True)
                    s.note("restart requested")
                    s.stop()
                    s.start(spec)
                    continue
                if s.proc and s.proc.poll() is None:
                    if stack.spec_hash(spec) != s.hash:
                        s.note("configuration or version changed: replacing")
                        s.stop()
                        s.start(spec)
                        s.backoff = 1.0
                    elif time.time() - s.started_at > 30:
                        s.backoff = 1.0
                    continue
                if s.proc is not None:  # it died on its own
                    s.last_exit = s.proc.returncode
                    s.note(f"exited with code {s.last_exit}; restarting in {s.backoff:.0f} s")
                    s.proc = None
                    s.restarts += 1
                    s.next_start = time.time() + s.backoff
                    s.backoff = min(s.backoff * 2, 15.0)
                    continue
                if time.time() >= s.next_start:
                    s.start(spec)
            write_report(svcs)
            stopping.wait(0.5)
    finally:
        for name in reversed(stack.SERVICES):
            svcs[name].stop()
        write_report(svcs)
        (stack.STATE / "supervisor.pid").unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
