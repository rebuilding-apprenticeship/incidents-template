"""INC-08 · Shadow notes (company mode)

For every note INC-08/<short-name>.md, these checks verify:
  1. The header has a Kind (incident, postmortem meeting or replay), the date of the incident or
     meeting, and the date you wrote it, not before the incident.
  2. The four parts are filled in your words, and the question part asks a question.
  3. At most 300 words in those parts.

At least one note is required. Reported, not pass/fail: how many you have against the minimum of
three, and notes written more than 2 working days after their incident or meeting.

What they cannot judge (your mentor will): content.
"""

from __future__ import annotations

import pytest

from harness import markdown as md
from harness import report
from harness import timeline as tl
from harness.repo import REPO, started, template, words, working_days_after

EX = "INC-08"
LIMIT = 300
KINDS = ("incident", "postmortem", "replay")
FOUND = sorted((REPO / EX).glob("*.md")) if (REPO / EX).is_dir() else []
PARTS = [
    ("What happened, as I understood it", ("what happened",), 20),
    ("What surprised me", ("surprised",), 10),
    ("One thing the responders did that I'd copy", ("copy",), 10),
    ("My question for the IC or author", ("question",), 5),
]


def test_at_least_one_note():
    started(EX)
    if not FOUND:
        pytest.fail(f"No shadow notes in {EX}/ yet.\nFix: python run.py start {EX} --name <short-name> creates one from course/templates/shadow-note.md.", pytrace=False)
    report.note(f"{EX}: {len(FOUND)} shadow note(s) of the 3 the programme asks for")


@pytest.mark.parametrize("path", FOUND, ids=[p.stem for p in FOUND])
def test_note(path):
    rel = str(path.relative_to(REPO))
    text = path.read_text(encoding="utf-8")
    f = tl.header(text)
    problems = []
    kind = md.norm(tl.field_value(f, "kind"))
    if sum(1 for k in KINDS if k in kind) != 1:
        problems.append("header: 'Kind' should be one of incident, postmortem meeting, replay")
    happened = tl.parse_date(tl.field_value(f, "date of incident or meeting", "date of incident", "date"))
    written = tl.parse_date(tl.field_value(f, "written"))
    if happened is None:
        problems.append("header: 'Date of incident or meeting' should be a date like 2026-10-05")
    if written is None:
        problems.append("header: 'Written' should be the date you wrote the note, like 2026-10-06")
    if happened and written:
        if written < happened:
            problems.append(f"header: written {written} is before the incident or meeting ({happened})")
        elif working_days_after(happened, written) > 2:
            report.note(f"{rel}: written {working_days_after(happened, written)} working days after; the brief asks for 2")
    tmpl = template("shadow-note.md")
    secs = [s for s in md.sections(text) if s.level >= 2]
    total = 0
    for name, keys, minimum in PARTS:
        s = md.find(secs, *keys)
        if s is None:
            problems.append(f"no '## {name}' section")
            continue
        mine = md.own_words(s, tmpl)
        n = words(" ".join(mine))
        total += n
        if n < minimum:
            problems.append(f"'{name}' has {n} words of your own; it needs at least {minimum}")
        if name.startswith("My question") and not any("?" in l for l in mine):
            problems.append(f"'{name}' doesn't ask a question (no '?')")
    if total > LIMIT:
        problems.append(f"{total} words in the four parts; the limit is {LIMIT}")
    if problems:
        pytest.fail(f"{rel} has problems:\n  - " + "\n  - ".join(problems), pytrace=False)
