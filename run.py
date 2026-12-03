"""Incidents (INC): every command for this repository. Run `python run.py` to see them.

The checks work the same on macOS, Linux and Windows. The game-day stack runs as ordinary processes
(no Docker) on Linux or macOS: in your codespace, or on your own Mac. Needs Python 3.11+ to start;
the checks' own tools are installed by uv (`python run.py setup`). The game-day stack is course/gameday/.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent
COURSE = REPO / "course"  # the programme's briefs, checks, game-day stack, tally, primer and templates
TRACK = "INC"

HELP = """Usage: python run.py <command>

  setup                             install the checks and tally (needs uv; Node 22+ for the TypeScript tally)
  doctor                            check that everything this track needs is installed
  update                            bring the programme's files up to date (never touches your work)
  start INC-01 [--name gd3-x]       start an exercise: branch and deliverable files (INC-04/05/08 need --name)
  check [INC-01]                    run an exercise's checks (default: the exercise of the current branch)
  check-all                         run the checks of every exercise you've started
  hooks                             run the current exercise's checks before each commit
  submit [INC-04]                   commit, push and print the review pull-request link

The game-day stack (on the host's machine):
  gameday-up [--variant py|ts]      start it: tally, its worker, Postgres, Redis, customers (the first time seeds data)
  gameday-down [--wipe]             stop it (--wipe also deletes its data)
  status [--watch]                  the dashboard: customers, tally, the worker, the database, changes, errors
  ops <command>                     the on-call toolbox: python run.py ops help

Running a game day (host):
  gameday <token>                   arm the scenario the facilitator gave you
  gameday-status                    is a game day running?
  hint <token>                      show a hint the facilitator released
  act <token>                       carry out a stakeholder action the facilitator released
  reset                             stand down: stop the scenario and restore the baseline
  record INC-07 [--dir INC-02/scribe]   copy the run record (injection and reset times) there
  try INC-06/scenario.json          INC-06: run your own scenario now
  seal INC-06/scenario.json         INC-06: seal your scenario into a token for the host"""

STUBS = {  # deliverables created from course/templates/ by `start`, never overwriting yours ({name}: --name)
    "INC-01": [("channel-log.md", "INC-01/channel-log.md"), ("reflection.md", "INC-01/reflection.md")],
    "INC-02": [("timeline-raw.md", "INC-02/scribe/timeline-raw.md"), ("timeline.md", "INC-02/scribe/timeline.md"),
               ("status-updates.md", "INC-02/comms/status-updates.md")],
    "INC-03": [("timeline.md", "INC-03/timeline.md"), ("roles-log.md", "INC-03/roles.md"), ("postmortem.md", "INC-03/postmortem.md")],
    "INC-05": [("postmortem-reading.md", "INC-05/{name}.md")],
    "INC-06": [("scenario.md", "INC-06/scenario.md"), ("scenario.json", "INC-06/scenario.json"),
               ("debrief-notes.md", "INC-06/debrief-notes.md"), ("self-assessment.md", "INC-06/self-assessment.md")],
    "INC-07": [("timeline.md", "INC-07/timeline.md"), ("roles-log.md", "INC-07/roles.md"), ("postmortem.md", "INC-07/postmortem.md")],
    "INC-08": [("shadow-note.md", "INC-08/{name}.md")],
}
NAMED = {"INC-04", "INC-05", "INC-08"}  # one file per game day, reading or note


def say(msg: str) -> None:
    print(msg, flush=True)


def fail(msg: str) -> int:
    print(msg, file=sys.stderr)
    return 1


def uv() -> str:
    found = shutil.which("uv")
    if not found:
        sys.exit("uv is not installed. Install it: https://docs.astral.sh/uv/getting-started/installation/\n"
                 "Then run: python run.py setup")
    return found


def call(cmd: list[str], cwd: Path = REPO) -> int:
    return subprocess.call(cmd, cwd=cwd)


def in_checks(*args: str, cwd: Path = REPO) -> int:
    """Run a command with the checks' Python environment."""
    return call([uv(), "run", "--project", str(COURSE / "checks"), "--quiet", *args], cwd=cwd)


def gameday(*args: str) -> int:
    """The game-day runner and toolbox (course/gameday/): standard-library Python, run with this Python.
    It runs from here, so paths you give it (INC-06/scenario.json) are relative to the repository."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in (str(COURSE), os.environ.get("PYTHONPATH")) if p)}
    return subprocess.call([sys.executable, "-m", *args], cwd=REPO, env=env)


def git(*args: str, check: bool = True) -> str:
    res = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if check and res.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed:\n{res.stderr.strip()}")
    return res.stdout.strip()


def code(arg: str) -> str | None:
    m = re.fullmatch(rf"(?:{TRACK}-?)?(\d{{1,2}})", arg.strip(), re.I)
    return f"{TRACK}-{int(m.group(1)):02d}" if m else None


def exercise(args: list[str]) -> tuple[str, list[str]]:
    """The exercise named first in args (INC-01, inc-01, 01 or 1), or the current branch's; and the rest of args."""
    if args and code(args[0]):
        ex, rest = code(args[0]), args[1:]
    else:
        branch = git("rev-parse", "--abbrev-ref", "HEAD", check=False)
        if not re.fullmatch(rf"{TRACK.lower()}-\d\d", branch):
            sys.exit(f"Say which exercise, e.g. python run.py check {TRACK}-01 (you're on branch '{branch}').")
        ex, rest = branch.upper(), args
    if not (COURSE / "briefs" / f"{ex}.md").exists():
        sys.exit(f"No exercise called {ex}. The exercises are INC-01 to INC-08 (see README.md).")
    return ex, rest


def started() -> list[str]:
    path = REPO / ".exercises"
    return [l.strip() for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def checks_dir(ex: str) -> Path:
    return COURSE / "checks" / ex.lower().replace("-", "")


def option(args: list[str], name: str) -> tuple[str, list[str]]:
    """The value after --name, and args without the two."""
    if name in args:
        i = args.index(name)
        if i + 1 < len(args):
            return args[i + 1], args[:i] + args[i + 2:]
        sys.exit(f"{name} needs a value.")
    return "", args


def one_arg(args: list[str], usage: str) -> str:
    if len(args) != 1:
        sys.exit(f"Usage: python run.py {usage}")
    return args[0]


# Commands ------------------------------------------------------------------------------------


def cmd_setup(args: list[str]) -> int:
    for project in ("course/checks", "course/tally/py"):
        if call([uv(), "sync", "--project", project, "--quiet", "--frozen", *(["--no-install-project"] if project == "course/tally/py" else [])]) != 0:
            return fail(f"Installing {project}'s tools failed. Run `python run.py doctor` to see what's missing.")
    npm = shutil.which("npm")
    major = version(["node", "--version"], r"v(\d+)") if shutil.which("node") else None
    if npm and major and major >= 22:
        if call([npm, "ci", "--silent", "--no-audit", "--no-fund", "--omit=dev"], cwd=COURSE / "tally" / "ts") != 0:
            return fail("npm ci in course/tally/ts failed.")
        say("Installed the TypeScript tally's dependencies.")
    else:
        say("Node 22+ not found: skipping the TypeScript tally (fine if you'll read the Python one).")
    say("Ready. Next: python run.py gameday-up --variant py   (or --variant ts), then python run.py start INC-01")
    return 0


def cmd_start(args: list[str]) -> int:
    if not args or not code(args[0]):
        return fail("Say which exercise: python run.py start INC-01")
    ex, rest = exercise(args)
    name, rest = option(rest, "--name")
    if ex in NAMED:
        if not name:
            return fail(f"{ex} makes one file each time. Give it a short name: python run.py start {ex} --name <short-name>\n"
                        "(lower-case letters, digits and hyphens, e.g. --name gd3-webhooks)")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
            return fail(f"--name should use lower-case letters, digits and hyphens only (found '{name}').")
    if ex not in started():
        with open(REPO / ".exercises", "a") as f:
            f.write(ex + "\n")
    if git("rev-parse", "--git-dir", check=False):
        branch = ex.lower()
        exists = subprocess.run(["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=REPO).returncode == 0
        git("switch", "--quiet", *([] if exists else ["-c"]), branch)
        say(f"On branch {branch}.")
    (REPO / ex).mkdir(exist_ok=True)
    stubs = list(STUBS.get(ex, []))
    if ex == "INC-04":
        existing = sorted(glob.glob(str(REPO / "INC-04" / f"*-{name}")))
        folder = Path(existing[0]).relative_to(REPO).as_posix() if existing else f"INC-04/{date.today().isoformat()}-{name}"
        stubs = [("postmortem.md", f"{folder}/postmortem.md")]
    for template, dest in stubs:
        dest = REPO / dest.format(name=name)
        if dest.exists():
            say(f"Kept {dest.relative_to(REPO).as_posix()} (already there)")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(COURSE / "templates" / template, dest)
        say(f"Created {dest.relative_to(REPO).as_posix()}")
    if ex == "INC-04":
        say("Rename the folder to the game day's date if it wasn't today.")
    if ex == "INC-08":
        say("Shadow notes stay in your company's copy of this repository (see course/briefs/INC-08.md).")
    say(f"\nBrief: course/briefs/{ex}.md\nWhen you're ready: python run.py check {ex}")
    return 0


def cmd_check(args: list[str]) -> int:
    ex, rest = exercise(args)
    if not checks_dir(ex).is_dir():
        return fail(f"No checks for {ex} yet.")
    return in_checks("pytest", str(checks_dir(ex).relative_to(REPO)), *rest)


def cmd_check_all(args: list[str]) -> int:
    if not started():
        return fail(f"No exercises started yet. Run: python run.py start {TRACK}-01")
    status = 0
    for ex in started():
        say(f"== {ex}")
        status |= cmd_check([ex]) != 0
    return status


def cmd_check_ci(args: list[str]) -> int:
    return in_checks("python", "course/checks/harness/ci.py")


def cmd_hooks(args: list[str]) -> int:
    git("config", "core.hooksPath", ".githooks")
    say("Installed: each commit on an exercise branch runs that exercise's checks. Skip once with git commit --no-verify.")
    return 0


def cmd_submit(args: list[str]) -> int:
    ex, _ = exercise(args)
    branch = ex.lower()
    deliverables = checks_dir(ex) / "deliverables.txt"
    if deliverables.exists():
        # a line may be a glob (INC-04/*/postmortem.md): at least one match is needed
        missing = [f.strip() for f in deliverables.read_text().splitlines()
                   if f.strip() and not f.startswith("#") and not glob.glob(str(REPO / f.strip()))]
        if missing:
            return fail("Not submitted. These deliverables are missing: " + " ".join(missing)
                        + f"\npython run.py start {ex} creates them from course/templates/ (see course/briefs/{ex}.md).")
    current = git("rev-parse", "--abbrev-ref", "HEAD")
    if current != branch:
        return fail(f"You're on '{current}'. Submit from the exercise branch: git switch {branch}")
    say(f"Running the {ex} checks first (they don't block submitting; your reviewer sees the result either way)…")
    if cmd_check([ex]) != 0:
        say("Some checks fail. Submitting anyway. Say why in the pull request.")
    git("add", "-A")
    if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=REPO).returncode != 0:
        git("commit", "--quiet", "-m", f"{ex}: submit for review")
    n = len(git("tag", "--list", f"{branch}-submitted-*").split())
    tag = f"{branch}-submitted-{n + 1}"
    git("tag", tag)
    git("push", "--quiet", "-u", "origin", branch)
    git("push", "--quiet", "origin", tag)
    remote = re.sub(r"\.git$", "", re.sub(r"^git@github\.com:", "https://github.com/", git("remote", "get-url", "origin")))
    say(f"\nSubmitted {ex} as {tag}.\n"
        f"Open the review pull request (first submission only): {remote}/compare/main...{branch}?expand=1\n"
        f"Then mark {ex} as submitted on the website. That reveals the post-submission notes.")
    return 0


# The game-day stack --------------------------------------------------------------------------


def no_windows() -> None:
    if os.name == "nt":
        sys.exit("The game-day stack runs on Linux or macOS. Host game days in a codespace (Code → Codespaces on GitHub); "
                 "the checks (start, check, submit) work here.")


def cmd_gameday_up(args: list[str]) -> int:
    no_windows()
    variant, _ = option(args, "--variant")
    return gameday("gameday.agent.gameday", "up", "--lang", variant or "py")


def cmd_gameday_down(args: list[str]) -> int:
    no_windows()
    return gameday("gameday.agent.gameday", "down", *(["--wipe"] if "--wipe" in args else []))


def cmd_status(args: list[str]) -> int:
    no_windows()
    return gameday("gameday.agent.status", *args)


def cmd_ops(args: list[str]) -> int:
    no_windows()
    return gameday("gameday.agent.ops", *args)


def cmd_arm(args: list[str]) -> int:
    no_windows()
    return gameday("gameday.agent.gameday", "arm", one_arg(args, "gameday <token>   (paste the token the facilitator gave you)"))


def cmd_gameday_status(args: list[str]) -> int:
    return gameday("gameday.agent.gameday", "status")


def cmd_hint(args: list[str]) -> int:
    return gameday("gameday.agent.gameday", "hint", one_arg(args, "hint <token>"))


def cmd_act(args: list[str]) -> int:
    return gameday("gameday.agent.gameday", "act", one_arg(args, "act <token>"))


def cmd_reset(args: list[str]) -> int:
    no_windows()
    return gameday("gameday.agent.gameday", "reset")


def cmd_record(args: list[str]) -> int:
    ex, rest = exercise(args) if args else (None, [])
    if not ex:
        return fail("Say which exercise: python run.py record INC-07   (INC-02: --dir INC-02/scribe)")
    folder, _ = option(rest, "--dir")
    return gameday("gameday.agent.gameday", "record", folder or ex)


def validate_scenario(path: str) -> bool:
    probe = ("import json, sys\nfrom harness.scenario import validate\n"
             "p = validate(json.load(open(sys.argv[1])))\nprint('\\n'.join(p)) if p else None\nsys.exit(1 if p else 0)")
    return in_checks("python", "-c", probe, str(Path(path).resolve()), cwd=COURSE / "checks") == 0


def cmd_try(args: list[str]) -> int:
    no_windows()
    path = one_arg(args, "try INC-06/scenario.json")
    if not validate_scenario(path):
        return fail("Fix the scenario first (python run.py check INC-06).")
    return gameday("gameday.agent.gameday", "try", str(Path(path).resolve()))


def cmd_seal(args: list[str]) -> int:
    path = one_arg(args, "seal INC-06/scenario.json")
    if not validate_scenario(path):
        return fail("Fix the scenario first (python run.py check INC-06).")
    return gameday("gameday.agent.gameday", "seal", str(Path(path).resolve()))


def version(cmd: list[str], pattern: str) -> int | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(pattern, out.stdout + out.stderr)
    return int(m.group(1)) if m else None


def cmd_doctor(args: list[str]) -> int:
    problems = 0

    def row(ok: bool | None, what: str, fix: str = "") -> None:
        nonlocal problems
        print({True: "ok  ", False: "FIX ", None: "note"}[ok] + " " + what + (f"\n       {fix}" if fix and ok is not True else ""))
        problems += ok is False

    in_codespace = bool(os.environ.get("CODESPACES"))
    row(None, "running in a GitHub codespace" if in_codespace else f"running on your own machine ({sys.platform})")
    row(sys.version_info >= (3, 11), f"Python {sys.version.split()[0]}", "Install Python 3.11 or newer.")
    row(shutil.which("git") is not None, "git", "Install git: https://git-scm.com/downloads")
    row(shutil.which("uv") is not None, "uv", "Install uv: https://docs.astral.sh/uv/getting-started/installation/")
    row((COURSE / "checks" / ".venv").exists(), "the checks' tools are installed", "Run: python run.py setup")
    if os.name == "nt":
        row(None, "Windows: the checks work here; the game-day stack doesn't. Host game days in a codespace.")
    else:
        sys.path.insert(0, str(COURSE))
        from gameday.agent import stack
        row(stack.tally_python().exists(), "tally's Python environment", "Run: python run.py setup")
        for name in ("postgres", "initdb", "psql"):
            try:
                row(True, f"Postgres: {stack.pg_bin(name)}")
            except stack.StackError as e:
                row(False, f"Postgres's {name}", str(e))
        try:
            row(True, f"Redis: {stack.redis_bin()}")
        except stack.StackError as e:
            row(False, "Redis", str(e))
        major = version(["node", "--version"], r"v(\d+)") if shutil.which("node") else None
        row(True if major and major >= 22 else None, f"Node {major}" if major else "Node isn't installed (only needed for the TypeScript tally)",
            "Install Node 22 or newer to run the TypeScript tally: https://nodejs.org/en/download")
        if os.geteuid() == 0:
            row(False, "you're root: Postgres refuses to run as root", "Run as an ordinary user (the codespace's default user is).")
        if sys.platform.startswith("linux"):
            sudo = shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0
            row(True if sudo else None, "sudo without a password (the disk-full game day mounts a RAM disk)" if sudo else
                "no password-less sudo: the disk-full game day can't run here", "Host game days in a codespace.")
        busy = []
        import socket
        for svc, port in stack.PORTS.items():
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    busy.append(f"{port} ({svc})")
        if busy and not stack.running():
            row(False, "ports in use by something else: " + ", ".join(busy), "Stop whatever is using them, then python run.py gameday-up.")
        elif stack.running():
            row(True, "the game-day stack is running (python run.py status)")
    free_gb = shutil.disk_usage(REPO).free / 1e9
    row(free_gb >= 2, f"{free_gb:.0f} GB free on disk", "Free up at least 2 GB.")
    print("\nAll set." if problems == 0 else f"\n{problems} thing(s) to fix above.")
    programme_note()
    return 1 if problems else 0


def programme():
    """The shared updater and this copy's template (.programme/), or (None, None) in a copy made before it existed."""
    import importlib.util
    import json
    if not (REPO / ".programme" / "update.py").exists():
        return None, None
    try:
        template = json.loads((REPO / ".programme" / "manifest.json").read_text())["template"]
    except (OSError, ValueError, KeyError):
        template = "rebuilding-apprenticeship/incidents-template"  # a copy made before manifests: update.py was fetched by hand
    spec = importlib.util.spec_from_file_location("programme_update", REPO / ".programme" / "update.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, template


def programme_note() -> None:
    """For doctor: say so if the programme's files have changed since this copy was made or last updated."""
    module, template = programme()
    if module and module.newer_version(REPO, template):
        print("\nnote The programme's files have been updated since your copy. Run: python run.py update")


def stack_running() -> bool:
    """The game-day supervisor's pid file, wherever this copy's stack keeps its state, names a live process."""
    for pidfile in (COURSE / "gameday" / "state" / "supervisor.pid", REPO / "gameday" / "state" / "supervisor.pid"):
        try:
            os.kill(int(pidfile.read_text()), 0)
            return True
        except (OSError, ValueError):
            continue
    return False


def cmd_update(args: list[str]) -> int:
    if stack_running() and "--dry-run" not in args:
        return fail("The game-day stack is running. Stop it first (python run.py gameday-down), then update.")
    module, template = programme()
    if not module:
        return fail("This repository can't update itself: it was made before `python run.py update` existed, or it's an "
                    "advanced-tier repository. Ask in your cohort's channel.")
    return module.main(REPO, template, args)


COMMANDS = {"setup": cmd_setup, "doctor": cmd_doctor, "start": cmd_start, "check": cmd_check, "check-all": cmd_check_all,
            "check-ci": cmd_check_ci, "hooks": cmd_hooks, "submit": cmd_submit, "update": cmd_update,
            "gameday-up": cmd_gameday_up, "gameday-down": cmd_gameday_down, "status": cmd_status, "ops": cmd_ops,
            "gameday": cmd_arm, "gameday-status": cmd_gameday_status, "hint": cmd_hint, "act": cmd_act, "reset": cmd_reset,
            "record": cmd_record, "try": cmd_try, "seal": cmd_seal}


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        say(HELP)
        return 0
    if argv[0] not in COMMANDS:
        return fail(f"Unknown command '{argv[0]}'.\n\n{HELP}")
    return COMMANDS[argv[0]](argv[1:])


if __name__ == "__main__":
    if sys.version_info < (3, 11):
        sys.exit(f"This needs Python 3.11 or newer; this is {sys.version.split()[0]}. Run `python3 run.py`, or install a newer Python.")
    sys.exit(main(sys.argv[1:]))
