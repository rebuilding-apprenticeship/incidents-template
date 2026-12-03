"""The game-day stack, from the host: tally's configuration and versions, the processes the
supervisor runs, the change log and the load generator's settings. Used by `python run.py ops`
(your toolbox), by the fault injector and by the game-day runner. Standard library only.

Everything runs as ordinary processes on this machine (your codespace), started and restarted by
the supervisor (agent/supervisor.py). Nothing here uses Docker.
"""

from __future__ import annotations

import functools
import getpass
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

GAMEDAY = Path(__file__).resolve().parents[1]
COURSE = GAMEDAY.parent  # the programme's part of the repository: course/
REPO = COURSE.parent
STATE = GAMEDAY / "state"
LOGS = STATE / "logs"
LOGVOL = STATE / "logvol"  # tally's log volume: a small RAM disk, so that it can fill up
PGDATA = STATE / "pgdata"
BUILDS = STATE / "builds"
CONTROL = STATE / "control"
BASELINE_ENV = GAMEDAY / "config" / "baseline.env"
TOKENS = GAMEDAY / "config" / "tokens.json"
VERSIONS = ["1.1.0", "1.1.1", "1.2.0"]
BASELINE_VERSION = "1.1.0"
LOGVOL_MB = 24

PORTS = {"tally": 28080, "fx": 28081, "hooks": 28082, "worker": 28100, "loadgen": 28101, "postgres": 25432, "redis": 26379}
TALLY_URL = f"http://127.0.0.1:{PORTS['tally']}"
DB_URL = f"postgresql://tally:tally@127.0.0.1:{PORTS['postgres']}/tally"
REDIS_URL = f"redis://127.0.0.1:{PORTS['redis']}/0"
SERVICES = ("postgres", "redis", "deps", "tally", "worker", "loadgen")  # in start order
LOADGEN_BASELINE = {"multiplier": 1.0, "jobs": {"finance-export": {"state": "off", "rate": 2}}}


class StackError(RuntimeError):
    pass


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# --- files under course/gameday/state/ ------------------------------------------------------------------

def read_env(path: Path) -> dict[str, str]:
    out = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def write_env(path: Path, values: dict[str, str], header: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(header + "".join(f"{k}={v}\n" for k, v in values.items()))
    tmp.replace(path)


def stack_env() -> dict[str, str]:
    return read_env(STATE / "stack.env")


def set_stack_env(**values: str) -> None:
    env = stack_env()
    env.update(values)
    write_env(STATE / "stack.env", env, "# Written by python run.py gameday-up and ops deploy. Don't edit.\n")


def init_state(lang: str) -> None:
    for d in (STATE, LOGS, BUILDS, CONTROL):  # LOGVOL: mount_logvol()
        d.mkdir(parents=True, exist_ok=True)
    set_stack_env(TALLY_LANG=lang, TALLY_VERSION=stack_env().get("TALLY_VERSION", BASELINE_VERSION))
    if not (STATE / "tally.env").exists():
        reset_config()
    if not (STATE / "loadgen.json").exists():
        write_loadgen(LOADGEN_BASELINE)
    (STATE / "changes.log").touch()


def reset_config() -> None:
    write_env(STATE / "tally.env", read_env(BASELINE_ENV), "# tally's running configuration. Change it with python run.py ops config set KEY=VALUE.\n")


def loadgen() -> dict:
    try:
        return json.loads((STATE / "loadgen.json").read_text())
    except (OSError, ValueError):
        return json.loads(json.dumps(LOADGEN_BASELINE))


def write_loadgen(data: dict) -> None:
    tmp = STATE / f"loadgen.json.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(data, indent=1) + "\n")
    tmp.replace(STATE / "loadgen.json")


# --- the programs the stack needs -------------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def pg_bin(name: str) -> str:
    """A Postgres server program (initdb, postgres, pg_ctl), which Linux packages keep off PATH."""
    found = shutil.which(name)
    if found:
        return found
    candidates = []
    if shutil.which("pg_config"):
        out = subprocess.run(["pg_config", "--bindir"], capture_output=True, text=True).stdout.strip()
        candidates.append(Path(out))
    candidates += sorted(Path("/usr/lib/postgresql").glob("*/bin"), reverse=True)
    candidates += sorted(Path("/opt/homebrew/opt").glob("postgresql@*/bin"), reverse=True)
    candidates += sorted(Path("/usr/local/opt").glob("postgresql@*/bin"), reverse=True)
    for d in candidates:
        if (d / name).exists():
            return str(d / name)
    raise StackError(f"can't find Postgres's {name}. In a codespace it's installed for you; on your own machine, "
                     "install Postgres 15 or newer (README.md, 'Setup').")


def psql_bin() -> str:
    try:
        return pg_bin("psql")
    except StackError:
        raise StackError("can't find psql (it comes with Postgres). See README.md, 'Setup'.") from None


@functools.lru_cache(maxsize=None)
def redis_bin() -> str:
    found = shutil.which("redis-server")
    if not found:
        raise StackError("can't find redis-server. In a codespace it's installed for you; on your own machine, install Redis "
                         "(README.md, 'Setup').")
    return found


def node_bin() -> str:
    found = shutil.which("node")
    if not found:
        raise StackError("can't find Node (needed for the TypeScript tally). Install Node 22 or newer.")
    return found


def tally_python() -> Path:
    return COURSE / "tally" / "py" / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")


# --- the RAM disk for tally's log volume ----------------------------------------------------------------

def logvol_size() -> int:
    st = os.statvfs(LOGVOL)
    return st.f_blocks * st.f_frsize


def logvol_mounted() -> bool:
    """True when the log volume is its own small disk (so that it can fill), not part of the main one."""
    try:
        return LOGVOL.is_dir() and os.stat(LOGVOL).st_dev != os.stat(STATE).st_dev and logvol_size() <= 64 * 2**20
    except OSError:
        return False


def mount_logvol(say=print) -> bool:
    """Make the log volume a 24 MB RAM disk. In a codespace (Linux) that's tmpfs, which needs sudo and the
    codespace's privileged setting; on macOS a RAM disk, which needs no password. Elsewhere: an ordinary
    folder, and the disk-full scenario can't run."""
    if LOGVOL.is_symlink() and not LOGVOL.exists():  # a RAM disk from before a restart: gone
        LOGVOL.unlink()
    LOGVOL.mkdir(parents=True, exist_ok=True)
    if logvol_mounted():
        return True
    if sys.platform.startswith("linux") and shutil.which("sudo"):
        r = subprocess.run(["sudo", "-n", "mount", "-t", "tmpfs", "-o", f"size={LOGVOL_MB}m,mode=1777", "tmpfs", str(LOGVOL)],
                           capture_output=True, text=True)
        if r.returncode == 0:
            return True
        say(f"note: couldn't mount the log volume as a RAM disk ({(r.stderr or r.stdout).strip()[:160]}).")
    elif sys.platform == "darwin":
        # diskutil mounts it under /Volumes without a password; the log volume is a link to it.
        r = subprocess.run(["hdiutil", "attach", "-nomount", f"ram://{LOGVOL_MB * 2048}"], capture_output=True, text=True)
        dev = r.stdout.strip().split()[0] if r.returncode == 0 and r.stdout.strip() else ""
        if dev:
            name = "tally-logs-" + hashlib.sha256(str(STATE).encode()).hexdigest()[:6]
            mnt = subprocess.run(["diskutil", "erasevolume", "HFS+", name, dev], capture_output=True, text=True)
            if mnt.returncode == 0:
                (STATE / "logvol.device").write_text(dev + "\n")
                if LOGVOL.is_symlink() or (LOGVOL.is_dir() and not any(LOGVOL.iterdir())):
                    LOGVOL.unlink() if LOGVOL.is_symlink() else LOGVOL.rmdir()
                    LOGVOL.symlink_to(f"/Volumes/{name}", target_is_directory=True)
                    return True
            subprocess.run(["hdiutil", "detach", dev], capture_output=True)
            say(f"note: couldn't mount the log volume as a RAM disk ({(mnt.stderr or mnt.stdout).strip()[:160]}).")
    say("note: tally's log volume is an ordinary folder here, so the disk-full game day can't run on this machine. "
        "Host game days in a codespace.")
    return False


def unmount_logvol() -> None:
    if not logvol_mounted():
        return
    if sys.platform == "darwin":
        dev = (STATE / "logvol.device").read_text().strip() if (STATE / "logvol.device").exists() else ""
        if dev:
            subprocess.run(["hdiutil", "detach", "-force", dev], capture_output=True)
        (STATE / "logvol.device").unlink(missing_ok=True)
        if LOGVOL.is_symlink():
            LOGVOL.unlink()
            LOGVOL.mkdir()
    else:
        subprocess.run(["sudo", "-n", "umount", str(LOGVOL)], capture_output=True)


# --- builds of each tally version -------------------------------------------------------------------

def build_dir(lang: str, version: str) -> Path:
    return BUILDS / f"{lang}-{version}"


def build(lang: str, version: str) -> Path:
    """tally <version>: course/tally/<lang> with the release's files on top (course/tally/releases/<version>/<lang>)."""
    src, rel, dest = COURSE / "tally" / lang, COURSE / "tally" / "releases" / version / lang, build_dir(lang, version)
    if dest.exists():
        shutil.rmtree(dest)
    skip = shutil.ignore_patterns(".venv", "node_modules", "__pycache__", ".pytest_cache", "tests")
    shutil.copytree(src, dest, ignore=skip)
    shutil.copytree(rel, dest, ignore=shutil.ignore_patterns(".keep"), dirs_exist_ok=True)
    if lang == "ts":
        os.symlink(src / "node_modules", dest / "node_modules", target_is_directory=True)
    return dest


# --- what the supervisor runs -----------------------------------------------------------------------

def service_specs() -> dict[str, dict]:
    """Each service's command, folder and environment. The supervisor (re)starts a service whenever its
    spec changes, the way a deploy or a configuration change replaces a container."""
    env = stack_env()
    lang, version = env.get("TALLY_LANG", "py"), env.get("TALLY_VERSION", BASELINE_VERSION)
    tally_env = {**read_env(STATE / "tally.env"), "DATABASE_URL": DB_URL, "REDIS_URL": REDIS_URL,
                 "TALLY_TOKENS_FILE": str(TOKENS), "TALLY_FX_URL": f"http://127.0.0.1:{PORTS['fx']}",
                 "TALLY_VERSION": version, "TALLY_AUDIT_LOG": str(LOGVOL / "audit.log"),
                 "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1", "NODE_ENV": "production"}
    if lang == "py":
        tally_cmd = [str(tally_python()), "-m", "tally"]
    else:
        tally_cmd = [node_bin(), "--experimental-strip-types", "--no-warnings", "src/main.ts"]
    build_at = str(build_dir(lang, version))
    pg = ["-D", str(PGDATA), "-p", str(PORTS["postgres"]), "-c", "listen_addresses=127.0.0.1", "-c", "unix_socket_directories=",
          "-c", "max_connections=80", "-c", "shared_buffers=64MB", "-c", "log_min_duration_statement=1000",
          "-c", "log_lock_waits=on", "-c", "max_parallel_workers_per_gather=0", "-c", "log_line_prefix=[%p] %u@%d app=%a "]
    tools = str(GAMEDAY / "tools")
    return {
        "postgres": {"cmd": [pg_bin("postgres"), *pg], "cwd": str(STATE), "env": {}, "stop": "SIGINT"},
        "redis": {"cmd": [redis_bin(), "--port", str(PORTS["redis"]), "--bind", "127.0.0.1", "--save", "", "--appendonly", "no",
                          "--maxmemory", "48mb", "--maxmemory-policy", "allkeys-lru"], "cwd": str(STATE), "env": {}},
        "deps": {"cmd": [sys.executable, "-u", "deps.py"], "cwd": tools,
                 "env": {"DEPS_FX_PORT": str(PORTS["fx"]), "DEPS_HOOKS_PORT": str(PORTS["hooks"])}},
        "tally": {"cmd": [*tally_cmd, "serve", "--host", "127.0.0.1", "--port", str(PORTS["tally"])], "cwd": build_at,
                  "env": tally_env, "health": f"{TALLY_URL}/healthz"},
        "worker": {"cmd": [*tally_cmd, "worker"], "cwd": build_at,
                   "env": {**tally_env, "DATABASE_URL": DB_URL + "?application_name=tally-worker",
                           "TALLY_WORKER_METRICS_PORT": str(PORTS["worker"]), "TALLY_AUDIT_LOG": ""}},
        "loadgen": {"cmd": [sys.executable, "-u", "loadgen.py"], "cwd": tools,
                    "env": {"TALLY_URL": TALLY_URL, "LOADGEN_STATE": str(STATE / "loadgen.json"),
                            "LOADGEN_METRICS_PORT": str(PORTS["loadgen"])}},
    }


def spec_hash(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:12]


def enabled() -> list[str]:
    """Services the supervisor should run. Postgres alone while seeding; all of them after."""
    try:
        return json.loads((STATE / "enabled.json").read_text())
    except (OSError, ValueError):
        return list(SERVICES)


def set_enabled(names: list[str]) -> None:
    (STATE / "enabled.json").write_text(json.dumps(names) + "\n")


def services() -> dict[str, dict]:
    """What the supervisor last reported: {name: {pid, state, started_at, restarts, spec}}."""
    try:
        return json.loads((STATE / "services.json").read_text())
    except (OSError, ValueError):
        return {}


def supervisor_pid() -> int | None:
    try:
        pid = int((STATE / "supervisor.pid").read_text())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def running() -> bool:
    return supervisor_pid() is not None


def ensure_state() -> None:
    if not (STATE / "stack.env").exists():
        raise StackError("the game-day stack hasn't been set up. Run: python run.py gameday-up --variant py (or ts)")
    if not running():
        raise StackError("the game-day stack isn't running. Start it: python run.py gameday-up")


def control(service: str, action: str) -> None:
    """Ask the supervisor to restart a service (a clean stop and start, not counted as a crash)."""
    if service not in SERVICES:
        raise StackError(f"no service {service!r}. Services: {', '.join(SERVICES)}")
    (CONTROL / f"{service}.{action}").write_text(iso(now()) + "\n")


def wait_started(service: str, after: float, timeout: float = 60) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        s = services().get(service, {})
        if s.get("state") == "running" and s.get("started_at", 0) >= after:
            return True
        time.sleep(0.3)
    return False


def kill(service: str, sig: int = signal.SIGKILL) -> None:
    """Signal a service's process directly. The supervisor sees it die and restarts it (a crash)."""
    pid = services().get(service, {}).get("pid")
    if pid:
        try:
            os.kill(pid, sig)
        except OSError:
            pass


# --- Postgres and Redis ---------------------------------------------------------------------------------

def psql(sql: str, user: str = "tally", app: str = "psql", check: bool = True, timeout: float = 120, db: str = "tally") -> str:
    r = subprocess.run([psql_bin(), "-h", "127.0.0.1", "-p", str(PORTS["postgres"]), "-U", user, "-d", db, "-X", "-q", "-At",
                        "-v", "ON_ERROR_STOP=1", "-c", sql], capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, "PGAPPNAME": app, "PGCONNECT_TIMEOUT": "5"})
    if check and r.returncode != 0:
        raise StackError(f"psql: {(r.stderr or r.stdout).strip()[-300:]}")
    return r.stdout


def redis_cli(*args: str, timeout: float = 30) -> str:
    """A Redis command, spoken directly (RESP) so that redis-cli needn't be installed."""
    import socket
    with socket.create_connection(("127.0.0.1", PORTS["redis"]), timeout=timeout) as s:
        s.sendall(f"*{len(args)}\r\n".encode() + b"".join(f"${len(a.encode())}\r\n{a}\r\n".encode() for a in args))
        f = s.makefile("rb")

        def read():
            line = f.readline().rstrip(b"\r\n").decode()
            kind, rest = line[:1], line[1:]
            if kind in "+-:":
                return ("(error) " if kind == "-" else "") + rest
            if kind == "$":
                return "(nil)" if rest == "-1" else f.read(int(rest) + 2)[:-2].decode(errors="replace")
            if kind == "*":
                return "\n".join(str(read()) for _ in range(max(int(rest), 0))) if rest != "-1" else "(nil)"
            return line
        return read()


# --- HTTP helpers ---------------------------------------------------------------------------------

def http(method: str, url: str, body=None, timeout: float = 5, headers: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"content-type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw and r.headers.get_content_type() == "application/json" else raw.decode())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw.decode(errors="replace")


def tally(method: str, path: str, token: str = "admin-token", body=None, timeout: float = 10):
    return http(method, TALLY_URL + path, body, timeout=timeout, headers={"Authorization": f"Bearer {token}"})


def healthy(timeout: float = 120) -> bool:
    deadline = time.time() + timeout
    while True:
        try:
            status, _ = http("GET", TALLY_URL + "/healthz", timeout=2)
            if status == 200:
                return True
        except OSError:
            pass
        if time.time() > deadline:
            return False
        time.sleep(1)


# --- the change log ---------------------------------------------------------------------------------

def who() -> str:
    return f"{getpass.getuser()} (ops)"


def changelog(who_: str, what: str, minutes_ago: float = 0) -> None:
    at = now() - timedelta(minutes=minutes_ago)
    with open(STATE / "changes.log", "a") as f:
        f.write(f"{iso(at)}\t{who_}\t{what}\n")


def changes() -> list[tuple[str, str, str]]:
    p = STATE / "changes.log"
    rows = [tuple(l.split("\t", 2)) for l in p.read_text().splitlines() if l.count("\t") >= 2] if p.exists() else []
    return sorted(rows)


# --- configuration and deploys ---------------------------------------------------------------------

def config() -> dict[str, str]:
    return read_env(STATE / "tally.env")


def set_config(values: dict[str, str | None]) -> None:
    current = config()
    for k, v in values.items():
        if v is None:
            current.pop(k, None)
        else:
            current[k] = v
    write_env(STATE / "tally.env", current, "# tally's running configuration. Change it with python run.py ops config set KEY=VALUE.\n")
    apply_tally()


def apply_tally(wait: bool = True) -> None:
    """Wait for the supervisor to replace tally and the worker with their new version or configuration."""
    if not wait or not running():
        return
    want = spec_hash(service_specs()["tally"])
    deadline = time.time() + 90
    while time.time() < deadline:
        s = services().get("tally", {})
        if s.get("spec") == want and s.get("state") == "running" and healthy(1):
            return
        time.sleep(0.5)
    raise StackError("tally didn't become healthy within 90 s. Look at: python run.py ops logs tally")


def version() -> str:
    return stack_env().get("TALLY_VERSION", BASELINE_VERSION)


def deploy(target: str, by: str, flush_cache: bool = True, say=print) -> None:
    """The deploy script. What it does, in order, is what happens in production."""
    lang = stack_env().get("TALLY_LANG", "py")
    if target not in VERSIONS:
        raise StackError(f"there is no tally {target}. Versions: {', '.join(VERSIONS)} (see course/tally/releases/CHANGELOG.md)")
    previous = version()
    say(f"deploy 1/4: building tally {target} ({lang})")
    if not build_dir(lang, target).exists():
        build(lang, target)
    say(f"deploy 2/4: replacing tally and the worker ({previous} -> {target})")
    set_stack_env(TALLY_VERSION=target)
    with open(STATE / "deploys.log", "a") as f:
        f.write(f"{iso(now())}\t{previous}\t{target}\t{by}\n")
    say("deploy 3/4: waiting for health checks")
    apply_tally()
    if flush_cache:
        # Cached balances were computed by the old version; clear them so none are served stale.
        say("deploy 4/4: clearing the balance cache")
        redis_cli("FLUSHALL")
    changelog(by, f"deployed tally {target} (was {previous})")


def previous_version() -> str | None:
    p = STATE / "deploys.log"
    if not p.exists():
        return None
    rows = [l.split("\t") for l in p.read_text().splitlines() if l.count("\t") >= 3]
    return rows[-1][1] if rows else None


def main_guard(fn):
    def run(*a, **k):
        try:
            return fn(*a, **k)
        except StackError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            return 130
    return run
