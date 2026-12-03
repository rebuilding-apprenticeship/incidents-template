"""Validate a fault-injector scenario config (INC-06's scenario.json). Pure Python, no stack needed.

    from harness.scenario import validate
    problems = validate(json.load(open("scenario.json")))   # [] means valid

Shape:
    {"id": "SCN-NN", "title": str, "level": "L1".."L4",
     "setup": [step], "inject": [step], "restore": [step], "hints": [str]}
    step = {"at": seconds after injection (number; inject only, optional elsewhere),
            "do": <primitive>, "args": {...}}

Reversible means: every state-changing primitive in setup or inject has its undo in restore.
"""

from __future__ import annotations

import re
from typing import Any

SERVICES = ("postgres", "redis", "deps", "tally", "worker", "loadgen")

# primitive -> {arg: kind}; kind ends in "?" when optional.
PRIMITIVES: dict[str, dict[str, str]] = {
    "config": {"set": "strmap"},
    "config_reset": {},
    "deploy": {"version": "str", "by": "str?", "flush_cache": "bool?"},
    "restart": {"service": "service"},
    "kill": {"service": "service"},
    "fill_disk": {"leave_mb": "number"},
    "free_disk": {},
    "sql": {"sql": "str", "app_name": "str", "background": "bool?", "user": "str?", "loop": "bool?", "pause": "number?"},
    "sql_terminate": {"app_names": "strlist"},
    "redis": {"command": "strlist"},
    "job": {"name": "str", "state": "onoff", "rate": "number?"},
    "traffic": {"multiplier": "number", "op": "str?"},
    "fx": {"service_ms": "number?", "concurrency": "number?"},
    "hooks": {"slow": "strlist?", "delay_ms": "number?"},
    "changelog": {"who": "str", "what": "str", "minutes_ago": "number?"},
}


def _ok(kind: str, v: Any) -> bool:
    kind = kind.rstrip("?")
    num = isinstance(v, (int, float)) and not isinstance(v, bool)
    return {
        "service": v in SERVICES,
        "strmap": isinstance(v, dict) and bool(v) and all(isinstance(k, str) and isinstance(x, str) for k, x in v.items()),
        "str": isinstance(v, str) and bool(v.strip()),
        "number": num,
        "bool": isinstance(v, bool),
        "strlist": isinstance(v, list) and bool(v) and all(isinstance(x, str) and x for x in v),
        "onoff": v in ("on", "off"),
    }[kind]


def _expect(kind: str) -> str:
    return {
        "service": f"one of {', '.join(SERVICES)}",
        "strmap": "a non-empty object of string to string",
        "str": "a non-empty string",
        "number": "a number",
        "bool": "true or false",
        "strlist": "a non-empty list of strings",
        "onoff": "on or off",
    }[kind.rstrip("?")]


def _steps(spec: dict, phase: str, problems: list[str]) -> list[dict]:
    steps = spec.get(phase)
    if not isinstance(steps, list):
        problems.append(f"'{phase}' should be a list of steps (found {type(steps).__name__})")
        return []
    good = []
    for i, step in enumerate(steps):
        where = f"{phase}[{i}]"
        if not isinstance(step, dict):
            problems.append(f"{where}: a step is an object like {{\"do\": \"config\", \"args\": {{…}}}}")
            continue
        do, args = step.get("do"), step.get("args", {})
        if do not in PRIMITIVES:
            problems.append(f"{where}: unknown primitive {do!r}. Known: {', '.join(PRIMITIVES)}")
            continue
        if not isinstance(args, dict):
            problems.append(f"{where} ({do}): 'args' should be an object")
            continue
        if phase == "inject" and "at" not in step:
            problems.append(f"{where} ({do}): inject steps need 'at' (seconds after injection, 0 for at once)")
        if "at" in step and (not isinstance(step["at"], (int, float)) or isinstance(step["at"], bool) or step["at"] < 0):
            problems.append(f"{where} ({do}): 'at' should be a number of seconds, 0 or more")
        spec_args = PRIMITIVES[do]
        for name, kind in spec_args.items():
            if name not in args:
                if not kind.endswith("?"):
                    problems.append(f"{where} ({do}): missing argument '{name}' ({_expect(kind)})")
            elif not _ok(kind, args[name]):
                problems.append(f"{where} ({do}): '{name}' should be {_expect(kind)} (found {args[name]!r})")
        for name in args:
            if name not in spec_args:
                problems.append(f"{where} ({do}): unknown argument '{name}' (known: {', '.join(spec_args) or 'none'})")
        good.append(step)
    return good


def _undone(step: dict, restore: list[dict]) -> str | None:
    """None if restore undoes step (or it needs no undo); otherwise what restore is missing."""
    do, a = step["do"], step.get("args", {})
    has = lambda name, pred=lambda _a: True: any(s["do"] == name and pred(s.get("args", {})) for s in restore)
    if do == "config":
        return None if has("config_reset") else "config_reset"
    if do == "deploy":
        return None if has("deploy") else "a deploy back to the steady-state version"
    if do == "fill_disk":
        return None if has("free_disk") else "free_disk"
    if do == "sql" and (a.get("background") is True or a.get("loop") is True):
        return None if has("sql_terminate", lambda r: a.get("app_name") in (r.get("app_names") or [])) else f"sql_terminate naming app_name {a.get('app_name')!r}"
    if do == "job" and a.get("state") == "on":
        return None if has("job", lambda r: r.get("name") == a.get("name") and r.get("state") == "off") else f"job {a.get('name')!r} state off"
    if do == "traffic":
        return None if has("traffic", lambda r: r.get("multiplier") == 1) else "traffic with multiplier 1"
    if do == "fx":
        return None if has("fx", lambda r: not r) else "fx with empty args (back to normal)"
    if do == "hooks":
        return None if has("hooks", lambda r: not r) else "hooks with empty args (back to normal)"
    return None


def validate(spec: dict) -> list[str]:
    """Problems with a scenario config; an empty list means it is valid and reversible."""
    if not isinstance(spec, dict):
        return ["the scenario should be a JSON object"]
    problems: list[str] = []
    if not isinstance(spec.get("id"), str) or not re.fullmatch(r"SCN-\d{2,3}", spec.get("id", "")):
        problems.append(f"'id' should look like SCN-17 (found {spec.get('id')!r})")
    if not isinstance(spec.get("title"), str) or not spec.get("title", "").strip():
        problems.append("'title' is empty")
    if spec.get("level") not in ("L1", "L2", "L3", "L4"):
        problems.append(f"'level' should be one of L1, L2, L3, L4 (found {spec.get('level')!r})")
    hints = spec.get("hints", [])
    if not isinstance(hints, list) or not all(isinstance(h, str) for h in hints):
        problems.append("'hints' should be a list of strings")
    known = {"id", "title", "level", "setup", "inject", "restore", "hints"}
    for k in spec:
        if k not in known:
            problems.append(f"unknown top-level field {k!r} (known: {', '.join(sorted(known))})")
    setup = _steps(spec, "setup", problems) if "setup" in spec else []
    inject = _steps(spec, "inject", problems)
    restore = _steps(spec, "restore", problems)
    if "inject" in spec and not spec.get("inject"):
        problems.append("'inject' is empty: a scenario needs at least one step that causes the fault")
    for phase, steps in (("setup", setup), ("inject", inject)):
        for i, step in enumerate(steps):
            missing = _undone(step, restore)
            if missing:
                problems.append(f"not reversible: {phase} step '{step['do']}' has no undo in 'restore' (add {missing})")
    return problems
