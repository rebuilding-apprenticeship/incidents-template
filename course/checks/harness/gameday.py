"""Game-day artefacts: the scribe's timeline (course/templates/timeline.md), the roles log
(course/templates/roles-log.md) and the run record that `python run.py record` copies in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from harness import markdown as md
from harness import report
from harness import timeline as tl
from harness.repo import REPO, iso, load_record

SEV = re.compile(r"\bSEV\s*-?\s*[1-4]\b", re.I)


@dataclass
class Timeline:
    label: str
    entries: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    date: object = None
    tz: object = None
    injected: int | None = None  # seconds since local midnight of `date`


def read_timeline(path, minimum: int = 5) -> Timeline:
    label = str(path.relative_to(REPO))
    t = Timeline(label)
    text = path.read_text(encoding="utf-8")
    f = tl.header(text)
    t.date = tl.parse_date(tl.field_value(f, "incident date", "date"))
    if t.date is None:
        t.problems.append("header: 'Incident date' should be a date like 2026-10-05")
    tz_text = tl.field_value(f, "timezone", "time zone")
    t.tz = tl.parse_tz(tz_text)
    if t.tz is None:
        t.problems.append(f"header: 'Timezone' should be UTC, an offset like UTC+05:30, or a name like Europe/London (found {tz_text or 'nothing'!r})")
    entries, untimed = tl.table_entries(text, "time")
    t.problems += untimed
    if entries and not {"who", "type", "event", "source"} <= set(entries[0].cells):
        t.problems.append("the table should have the columns | Time | Who | Type | Event | Source | (see course/templates/timeline.md)")
    bad_type, no_who, no_event = [], [], []
    for e in entries:
        kind = md.norm(e.cells.get("type", ""))
        e.kind = next((k for k in tl.TYPES if k in kind), "")
        if not e.kind:
            bad_type.append(f"{e.raw_time} ({e.cells.get('type', '')!r})")
        if tl.placeholder(e.cells.get("who", "")):
            no_who.append(e.raw_time)
        if tl.placeholder(e.cells.get("event", "")):
            no_event.append(e.raw_time)
    if bad_type:
        t.problems.append(f"rows whose Type isn't one of {', '.join(tl.TYPES)}: {', '.join(bad_type[:5])}")
    if no_who:
        t.problems.append(f"rows without a Who: {', '.join(no_who[:6])}")
    if no_event:
        t.problems.append(f"rows without an Event: {', '.join(no_event[:6])}")
    if len(entries) < minimum:
        t.problems.append(f"{len(entries)} timed rows; a game-day timeline needs at least {minimum}")
    t.problems += tl.order(entries)
    t.entries = entries
    return t


def with_record(t: Timeline, folder) -> dict | None:
    """Load the run record and work out the injection time in the timeline's clock; report what was found."""
    record, note = load_record(folder)
    if record is None:
        report.note(f"{t.label}: {note}")
        return None
    inj = iso(record.get("injected_at"))
    if inj is None:
        report.note(f"{t.label}: the run record has no injection time (injected_at is {record.get('injected_at')!r}): was the scenario injected?")
        return record
    if t.date is None or t.tz is None:
        report.note(f"{t.label}: can't line the run record up with your times without the header's Incident date and Timezone")
        return record
    t.injected = tl.from_utc(inj, t.date, t.tz)
    report.note(f"{t.label}: injection at {tl.hhmm(t.injected)} ({note})")
    return record


def since_injection(t: Timeline, seconds: int) -> str:
    if t.injected is None:
        return ""
    return f", {tl.minutes(seconds - t.injected)} after injection"


def report_shape(t: Timeline) -> None:
    """Severity, mitigation, approvals and gaps, as reported numbers (not pass/fail)."""
    if not t.entries:
        return
    sev = next((e for e in t.entries if SEV.search(e.text)), None)
    if sev:
        report.note(f"{t.label}: first severity declaration at {sev.hhmm}{since_injection(t, sev.seconds)}")
    mit = next((e for e in t.entries if re.search(r"mitigat", e.text, re.I) and e.kind in ("decision", "action", "observation")), None)
    if mit:
        report.note(f"{t.label}: first mitigation entry at {mit.hhmm}{since_injection(t, mit.seconds)}")
    unapproved = unapproved_actions(t.entries)
    actions = [e for e in t.entries if e.kind == "action"]
    report.note(f"{t.label}: {len(actions)} action(s), {len(unapproved)} with no decision in the 5 minutes before them"
                + (f" ({', '.join(e.hhmm for e in unapproved[:6])})" if unapproved else ""))
    together = concurrent(unapproved)
    if together:
        report.note(f"{t.label}: un-approved actions by different people within 2 minutes of each other: {', '.join(together)}")
    longest = max(((b - a), a) for a, b in tl.gaps(t.entries, t.injected if t.injected is not None and t.injected < t.entries[0].seconds else None)) if len(t.entries) > 1 else None
    if longest:
        report.note(f"{t.label}: longest gap between entries {tl.minutes(longest[0])}, from {tl.hhmm(longest[1])}")


def unapproved_actions(entries) -> list:
    out = []
    for i, e in enumerate(entries):
        if e.kind != "action":
            continue
        if not any(d.kind == "decision" and 0 <= e.seconds - d.seconds <= 300 for d in entries[: i + 1]):
            out.append(e)
    return out


def concurrent(actions) -> list[str]:
    out = []
    for a, b in zip(actions, actions[1:]):
        if b.seconds - a.seconds <= 120 and md.norm(a.cells.get("who", "")) != md.norm(b.cells.get("who", "")):
            out.append(f"{a.hhmm} and {b.hhmm}")
    return out


def read_roles(path) -> tuple[dict[str, str], list[str]]:
    """{role: name} from the roles table, and problems."""
    text = path.read_text(encoding="utf-8")
    secs = md.sections(text)
    rows = []
    for s in secs:
        rows = [r for r in md.table(s) if "role" in r and not all(tl.placeholder(v) for v in r.values())]
        if rows:
            break
    roles, problems = {}, []
    for r in rows:
        name = r.get("name") or r.get("who") or ""
        if not tl.placeholder(name):
            roles[md.norm(r["role"])] = name.strip()
    ic = next((n for k, n in roles.items() if k in ("ic", "incident commander") or "commander" in k or k.split()[:1] == ["ic"]), None)
    if ic is None:
        problems.append("no incident commander: the roles table needs a row 'Incident commander (IC)' with a name")
    for want in ("comms", "scribe", "ops"):
        if not any(want in k or (want == "comms" and "communication" in k) or (want == "ops" and "operation" in k) for k in roles):
            problems.append(f"no name for {want.title()} (in a small team one person holds several roles: write their name in each row)")
    if ic:
        roles["__ic__"] = ic
    return roles, problems
