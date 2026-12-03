"""Structural checks for a postmortem written from course/templates/postmortem.md (curriculum §6.1).

Used by INC-03, INC-04 and INC-07. Everything here is structure: whether the parts are there and
filled in. Whether the reasoning is any good is the reviewer's job, with the rubric in
course/templates/postmortem-rubric.md.

Blame language never fails a check. It produces a review prompt, printed at the end of the run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from harness import markdown as md
from harness import timeline as tl
from harness.repo import words

SECTIONS = [
    # (name in the template, heading keywords, minimum words of your own)
    ("1. Summary", ("summary",), 25),
    ("2. Impact", ("impact",), 20),
    ("3. Timeline", ("timeline",), 0),
    ("4. What happened", ("what happened", "narrative"), 80),
    ("5. Contributing factors", ("contributing",), 0),
    ("6. What went well", ("went well",), 8),
    ("7. What was difficult", ("difficult",), 8),
    ("8. Agent involvement", ("agent",), 3),
    ("9. Action items", ("action item",), 0),
    ("10. Open questions", ("open question",), 5),
]
BLAME = ("should have", "shouldn't have", "should not have", "careless", "failed to", "negligent",
         "human error", "obviously", "just needed to")
TYPES = ("prevent", "detect", "mitigate", "process")
VAGUE_OWNERS = {"tbd", "team", "the team", "someone", "everyone", "all", "owner", "n a", "na", "none", "us", "we", "eng", "engineering"}
STATUSES = ("draft", "in review", "final")


@dataclass
class Result:
    problems: list[str] = field(default_factory=list)
    prompts: list[str] = field(default_factory=list)
    date: object = None
    severity: str = ""
    author: str = ""
    timeline: list = field(default_factory=list)


def check(text: str, template: str, label: str) -> Result:
    r = Result()
    _header(text, r)
    secs = [s for s in md.sections(text) if s.level >= 2]
    for name, keys, minimum in SECTIONS:
        s = md.find(secs, *keys)
        if s is None:
            r.problems.append(f"no '## {name}' section (headings are matched by keyword: {' or '.join(repr(k) for k in keys)})")
            continue
        mine = md.own_words(s, template)
        if minimum and words(" ".join(mine)) < minimum:
            r.problems.append(f"'{name}' has {words(' '.join(mine))} words of your own; it needs at least {minimum}")
        if name.startswith("3."):
            _timeline(s, r)
        elif name.startswith("5."):
            _factors(s, template, r)
        elif name.startswith("9."):
            _actions(s, r)
    _blame(text, label, r)
    return r


def _header(text: str, r: Result) -> None:
    f = tl.header(text)
    date = tl.field_value(f, "date of incident", "date")
    r.date = tl.parse_date(date)
    if r.date is None:
        r.problems.append(f"header: 'Date of incident' should be a date like 2026-10-05 (found {date or 'nothing'!r})")
    sev_text = tl.field_value(f, "severity")
    sev = None if tl.placeholder(sev_text) else re.search(r"\bSEV\s*-?\s*([1-4])\b", sev_text, re.I)
    if sev:
        r.severity = f"SEV{sev.group(1)}"
    else:
        r.problems.append("header: 'Severity' should be one of SEV1, SEV2, SEV3, SEV4 (see course/templates/severity.md)")
    if tl.placeholder(tl.field_value(f, "duration")):
        r.problems.append("header: 'Duration' is empty. Give detection to resolution, e.g. '14:31 to 15:12 (41 min)'")
    r.author = tl.field_value(f, "author")
    if tl.placeholder(r.author):
        r.problems.append("header: 'Author' is empty")
    status = md.norm(tl.field_value(f, "status"))
    if sum(1 for s in STATUSES if s in status) != 1:
        r.problems.append("header: 'Status' should be one of Draft, In review, Final (pick one)")


def _timeline(s: md.Section, r: Result) -> None:
    entries, untimed = tl.table_entries(s.text, "time")
    r.timeline = entries
    for p in untimed:
        r.problems.append(f"timeline {p}")
    if len(entries) < 5:
        r.problems.append(f"'3. Timeline' has {len(entries)} timed rows; it needs at least 5 (a table: | Time | Event | Source |)")
    for p in tl.order(entries):
        r.problems.append(f"timeline out of order: {p}")
    if entries and "source" not in entries[0].cells:
        r.problems.append("'3. Timeline' has no Source column. Say where each time comes from (channel, python run.py status, ops logs, run record)")
    else:
        unsourced = [e.raw_time for e in entries if tl.placeholder(e.cells.get("source", ""))]
        if unsourced:
            r.problems.append(f"timeline rows without a source: {', '.join(unsourced[:6])}{' …' if len(unsourced) > 6 else ''}")


def _factors(s: md.Section, template: str, r: Result) -> None:
    seen = {l.strip() for l in md.strip_comments(template).splitlines()}
    items = [i for i in md.list_items(s) if f"- {i}" not in seen]
    items += [l.strip("# ").strip() for l in s.lines if re.match(r"^#{3,6}\s+\S", l) and l.strip() not in seen]
    distinct = {md.norm(i) for i in items if md.norm(i)}
    if len(distinct) < 2:
        r.problems.append(
            f"'5. Contributing factors' lists {len(distinct)} factor(s); it needs at least 2, each as a list item "
            "or a ### heading. One 'root cause' is the failure mode the section exists to avoid."
        )


def _actions(s: md.Section, r: Result) -> None:
    rows = [row for row in md.table(s) if not all(tl.placeholder(v) for v in row.values())]
    if not rows:
        r.problems.append("'9. Action items' has no filled rows in its table (| # | Action | Type | Owner | Due | Tracking link |)")
        return
    col = lambda row, key: next((v for k, v in row.items() if key in k.split() or k.startswith(key)), "")
    for n, row in enumerate(rows, 1):
        action, kind, owner, due = col(row, "action"), md.norm(col(row, "type")), col(row, "owner"), col(row, "due")
        ref = f"action item {row.get('', '') or n}"
        if tl.placeholder(action) or words(action) < 3:
            r.problems.append(f"{ref}: the action is missing or under 3 words")
        if sum(1 for t in TYPES if t in kind) != 1:
            r.problems.append(f"{ref}: Type should be one of prevent, detect, mitigate, process (found {col(row, 'type')!r})")
        if tl.placeholder(owner) or md.norm(owner) in VAGUE_OWNERS:
            r.problems.append(f"{ref}: no owner. Name a person (found {owner!r})")
        if tl.parse_date(due) is None:
            r.problems.append(f"{ref}: Due should be a date like 2026-11-20 (found {due!r})")


def _blame(text: str, label: str, r: Result) -> None:
    for n, line in enumerate(md.strip_comments(text).splitlines(), 1):
        low = line.lower().replace("’", "'")
        for phrase in BLAME:
            if re.search(rf"\b{re.escape(phrase)}\b", low):
                r.prompts.append(f"{label} line {n}: \"{phrase}\" in: {line.strip()[:110]}")
