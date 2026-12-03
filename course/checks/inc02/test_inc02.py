"""INC-02 · Role rotation: Scribe and Comms

Both roles must be done for INC-02 to pass. Each check says which role it is about.

Scribe (INC-02/scribe/):
  1. timeline-raw.md has at least 10 timed lines.
  2. timeline.md has a date and time zone, a | Time | Who | Type | Event | Source | table with at
     least 8 rows in time order, each with a valid type.
  3. At least one entry per 10 minutes of the incident window (from the injection if the run record
     is there, otherwise from your first entry, to your last).
  4. At least one hypothesis, one decision and one action.

Comms (INC-02/comms/):
  1. status-updates.md has at least 3 updates, each with STATUS, Impact, What we're doing and
     Next update, and a STATUS from the template's list.
  2. No gap between updates over 15 minutes (2 minutes' grace), and each update posted by the
     time the update before promised (same grace).
  3. A stakeholder questions section, with your replies or "None were asked."

Reported, not pass/fail: time from injection to your first entry or update.

What they cannot judge (the facilitator and your mentor will): whether the timeline is right,
whether someone could find the key moment in 10 seconds, whether a non-engineer would understand
your updates.
"""

from __future__ import annotations

import re

import pytest

from harness import gameday as gd
from harness import markdown as md
from harness import report
from harness import timeline as tl
from harness.repo import REPO, need, started, template

EX = "INC-02"
STATUSES = ("investigating", "identified", "mitigating", "monitoring", "resolved")
CADENCE, GRACE = 15 * 60, 2 * 60


def _role(name: str):
    folder = started(EX) / name
    if not folder.is_dir():
        pytest.fail(
            f"The {name} role isn't done yet: there's no {EX}/{name}/ folder.\n"
            f"INC-02 needs both roles, on two game days. Fix: python run.py start {EX} creates both folders.",
            pytrace=False,
        )
    return folder


def _fail(label, problems, fix=""):
    pytest.fail(f"{label} has problems:\n  - " + "\n  - ".join(problems) + (f"\n{fix}" if fix else ""), pytrace=False)


def _scribe():
    folder = _role("scribe")
    path = folder / "timeline.md"
    need(path, f"Fix: python run.py start {EX} creates it from course/templates/timeline.md.")
    t = gd.read_timeline(path, minimum=8)
    gd.with_record(t, folder)
    return t


# --- Scribe -----------------------------------------------------------------------------------

def test_scribe_raw_timeline():
    path = _role("scribe") / "timeline-raw.md"
    text = need(path, f"Fix: python run.py start {EX} creates it. Paste the notes you wrote during the game day.")
    n = len(tl.line_entries(text))
    if n < 10:
        pytest.fail(
            f"{path.relative_to(REPO)}: {n} timed lines; expected at least 10.\n"
            "Each note starts with its time: '14:32 Asha: p95 POST /transfers 2.4 s on the status dashboard'. Keep them as written.",
            pytrace=False,
        )


def test_scribe_clean_timeline():
    t = _scribe()
    if t.problems:
        _fail(t.label, t.problems, "Fix: see course/templates/timeline.md for the header, the columns and the types.")


def test_scribe_one_entry_per_ten_minutes():
    t = _scribe()
    if len(t.entries) < 2:
        pytest.fail(f"{t.label}: too few timed rows to measure coverage (see the clean-timeline check).", pytrace=False)
    start = t.injected if t.injected is not None and t.injected < t.entries[0].seconds else None
    holes = [(a, b) for a, b in tl.gaps(t.entries, start) if b - a > 600]
    if start is not None:
        report.note(f"{t.label}: first entry {tl.minutes(t.entries[0].seconds - start)} after injection")
    elif t.injected is not None:
        report.note(f"{t.label}: first entry {tl.minutes(t.injected - t.entries[0].seconds)} before injection (steady state covered)")
    if holes:
        spans = ", ".join(f"{tl.hhmm(a)}–{tl.hhmm(b)} ({tl.minutes(b - a)})" for a, b in holes)
        pytest.fail(
            f"{t.label}: gaps over 10 minutes with no entry: {spans}.\n"
            "Expected: at least one entry in every 10 minutes"
            + (" from the injection" if start is not None else "") + " to the end.\n"
            "If nothing happened, that's an entry too: '14:50 · observation · Ops still reading logs, no new hypothesis'.",
            pytrace=False,
        )


def test_scribe_captured_hypotheses_decisions_actions():
    t = _scribe()
    kinds = {e.kind for e in t.entries}
    missing = [k for k in ("hypothesis", "decision", "action") if k not in kinds]
    if missing:
        pytest.fail(
            f"{t.label}: no {', no '.join(missing)} rows.\n"
            "Expected: the hypotheses the team named (including wrong ones), the IC's decisions, and the actions taken.\n"
            "These are what the postmortem is built from.",
            pytrace=False,
        )


# --- Comms ------------------------------------------------------------------------------------

def _updates():
    folder = _role("comms")
    path = folder / "status-updates.md"
    text = need(path, f"Fix: python run.py start {EX} creates it from course/templates/status-updates.md.")
    body = md.find([s for s in md.sections(text) if s.level >= 2], "updates")
    lines = body.lines if body else md.strip_comments(text).splitlines()
    updates, problems, cur = [], [], None
    for raw in lines:
        s = raw.strip()
        t = tl.leading_time(s)
        m = re.search(r"status\s*:\s*(.*)$", s, re.I)
        if t and m:
            cur = {"seconds": t[0], "raw": t[1], "status": m.group(1).strip(), "fields": {}}
            updates.append(cur)
            continue
        if not s:
            continue
        if cur is not None and ":" in s:
            k, v = s.split(":", 1)
            cur["fields"][md.norm(k.strip("-*_ "))] = v.strip()
    for u in updates:
        where = f"update at {u['raw']}"
        if not any(st in u["status"].lower() for st in STATUSES):
            problems.append(f"{where}: STATUS should be one of Investigating, Identified, Mitigating, Monitoring, Resolved (found {u['status']!r})")
        f = u["fields"]
        if tl.placeholder(f.get("impact", "")):
            problems.append(f"{where}: no 'Impact:' line")
        if tl.placeholder(next((v for k, v in f.items() if k.startswith("what were doing") or k.startswith("what we are doing")), "")):
            problems.append(f"{where}: no \"What we're doing:\" line")
        nxt = f.get("next update", "")
        u["next"] = tl.parse_time(nxt)
        if u["next"] is None and "resolved" not in u["status"].lower():
            problems.append(f"{where}: 'Next update:' should give a time, HH:MM (found {nxt!r})")
    if len(updates) < 3:
        problems.append(f"{len(updates)} updates found; expected at least 3, each starting '[HH:MM] STATUS: …' on its own line")
    return path, text, updates, problems


def test_comms_updates_have_the_four_fields():
    path, _, _, problems = _updates()
    if problems:
        _fail(str(path.relative_to(REPO)), problems, "Fix: copy each update as posted, in the format in course/templates/status-updates.md.")


def test_comms_cadence():
    path, text, updates, _ = _updates()
    if len(updates) < 2:
        pytest.fail(f"{path.relative_to(REPO)}: fewer than 2 updates, so there's no cadence to check.", pytrace=False)
    entries = [tl.Entry(u["seconds"], u["raw"], u["status"]) for u in updates]
    problems = list(tl.order(entries))
    for u, e in zip(updates, entries):
        u["seconds"] = e.seconds
    for a, b in zip(updates, updates[1:]):
        gap = b["seconds"] - a["seconds"]
        if gap > CADENCE + GRACE:
            problems.append(f"{tl.hhmm(a['seconds'])} to {tl.hhmm(b['seconds'])}: {tl.minutes(gap)} between updates (at most 15)")
        if a.get("next"):
            promised = a["next"][0] + (a["seconds"] // tl.DAY) * tl.DAY
            if promised < a["seconds"] - 12 * 3600:
                promised += tl.DAY
            if b["seconds"] > promised + GRACE:
                problems.append(f"update at {tl.hhmm(a['seconds'])} promised the next at {a['next'][1]}; it came at {tl.hhmm(b['seconds'])}")
    f = tl.header(text)
    t = gd.Timeline(str(path.relative_to(REPO)), date=tl.parse_date(tl.field_value(f, "incident date", "date")),
                    tz=tl.parse_tz(tl.field_value(f, "timezone", "time zone")))
    gd.with_record(t, path.parent)
    if t.injected is not None:
        report.note(f"{t.label}: first update {tl.minutes(updates[0]['seconds'] - t.injected)} after injection")
    if problems:
        _fail(str(path.relative_to(REPO)), problems,
              "Stakeholders plan around 'Next update'. If you have nothing new, post that: 'No change; next update at 14:45'.")


def test_comms_stakeholder_questions():
    path = _role("comms") / "status-updates.md"
    text = need(path)
    s = md.find(md.sections(text), "stakeholder question", "question")
    if s is None:
        pytest.fail(f"{path.relative_to(REPO)}: no '## Stakeholder questions' section.", pytrace=False)
    if not md.own_words(s, template("status-updates.md")):
        pytest.fail(
            f"{path.relative_to(REPO)}: 'Stakeholder questions' is empty.\n"
            "Expected: each question the facilitator asked as a stakeholder, with your reply as posted, or 'None were asked.'",
            pytrace=False,
        )
