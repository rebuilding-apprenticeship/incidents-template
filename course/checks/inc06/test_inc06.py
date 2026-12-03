"""INC-06 · Facilitate a game day

What these checks verify:
  1. INC-06/scenario.md has a '## SCN-NN · Title · Ln' heading and all eight rows of the authoring
     template filled in your words, including Reset.
  2. INC-06/scenario.json is a valid fault-injector config: known primitives, required arguments,
     and reversible (every state-changing setup or inject step has its undo in restore).
  3. The document's id and level match the config's.
  4. INC-06/debrief-notes.md has facts, feelings, findings, future, and the team's answers to the
     three feedback questions.
  5. INC-06/self-assessment.md has 50 to 300 words.

What they cannot judge (your mentor and the team will): whether the scenario is realistic and at
the right level, and how you facilitated. Whether restore really brings the system back to steady
state is checked on the stack, in the playtest.
"""

from __future__ import annotations

import json
import re

import pytest

from harness import markdown as md
from harness import report
from harness import timeline as tl
from harness.repo import REPO, load_record, need, started, template, words
from harness.scenario import validate

EX = "INC-06"
HEADING = re.compile(r"\bSCN-(\d{2,3})\s*[·|:\-–—]\s*(.+?)\s*[·|:\-–—]\s*L([1-4])\b")
ROWS = ("injection", "symptoms", "red herrings", "injects", "expected mitigation", "learning focus", "debrief questions", "reset")
DEBRIEF = (("Facts", ("facts",)), ("Feelings", ("feelings",)), ("Findings", ("findings",)), ("Future", ("future",)))
FEEDBACK = ("realistic", "fair", "learn")


def _fail(rel, problems, fix=""):
    pytest.fail(f"{rel} has problems:\n  - " + "\n  - ".join(problems) + (f"\n{fix}" if fix else ""), pytrace=False)


def _doc():
    path = started(EX) / "scenario.md"
    text = need(path, f"Fix: python run.py start {EX} creates it from course/templates/scenario.md.")
    head = next((m for line in md.strip_comments(text).splitlines() if line.startswith("#") and (m := HEADING.search(line))), None)
    return path, text, head


def _config():
    path = started(EX) / "scenario.json"
    raw = need(path, f"Fix: python run.py start {EX} creates an empty config from course/templates/scenario.json.")
    try:
        return path, json.loads(raw)
    except ValueError as e:
        pytest.fail(f"{path.relative_to(REPO)} isn't valid JSON: {e}", pytrace=False)


def test_scenario_document_complete():
    path, text, head = _doc()
    problems = []
    if head is None:
        problems.append("no heading like '## SCN-17 · Merchant dashboards throttled · L2' (the template's first line)")
    tmpl_rows = {md.norm(k): v for k, v in _rows(template("scenario.md")).items()}
    rows = {md.norm(k): v for k, v in _rows(text).items()}
    for name in ROWS:
        value = rows.get(name)
        if value is None:
            problems.append(f"no '{name.title()}' row in the table")
        elif tl.placeholder(value) or value.strip() == tmpl_rows.get(name, "").strip() or words(value) < 4:
            problems.append(f"'{name.title()}' isn't filled in (or has under 4 words)")
    if problems:
        _fail(str(path.relative_to(REPO)), problems, "Fix: fill every row of the template in course/templates/scenario.md.")


def _rows(text: str) -> dict[str, str]:
    out = {}
    for line in md.strip_comments(text).splitlines():
        s = line.strip()
        if s.startswith("|") and not re.fullmatch(r"\|?[\s:|-]+\|?", s):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) >= 2 and md.norm(cells[0]) not in ("field", ""):
                out[cells[0].strip("* ")] = " | ".join(cells[1:])
    return out


def test_config_valid_and_reversible():
    path, spec = _config()
    problems = validate(spec)
    if problems:
        _fail(str(path.relative_to(REPO)), problems, "The primitives and their arguments are in course/gameday/README.md.")


def test_document_matches_config():
    _, _, head = _doc()
    path, spec = _config()
    if head is None or not isinstance(spec, dict):
        pytest.fail("Can't compare: fix the scenario document's heading and the config first (see the checks above).", pytrace=False)
    problems = []
    if spec.get("id") != f"SCN-{head.group(1)}":
        problems.append(f"the document says SCN-{head.group(1)}, scenario.json says {spec.get('id')!r}")
    if spec.get("level") != f"L{head.group(3)}":
        problems.append(f"the document says L{head.group(3)}, scenario.json says {spec.get('level')!r}")
    if problems:
        _fail("INC-06/scenario.md and scenario.json", problems)


def test_debrief_notes():
    folder = started(EX)
    path = folder / "debrief-notes.md"
    text = need(path, f"Fix: python run.py start {EX} creates it from course/templates/debrief-notes.md.")
    tmpl = template("debrief-notes.md")
    secs = [s for s in md.sections(text) if s.level >= 2]
    problems = []
    for name, keys in DEBRIEF:
        s = md.find(secs, *keys)
        if s is None:
            problems.append(f"no '## {name}' section")
        elif words(" ".join(md.own_words(s, tmpl))) < 10:
            problems.append(f"'{name}' has under 10 words of your own")
    fb = md.find(secs, "feedback")
    if fb is None:
        problems.append("no '## Team feedback' section")
    else:
        answered = [l for l in md.own_words(fb, tmpl)]
        for q in FEEDBACK:
            line = next((l for l in answered if q in l.lower()), "")
            answer = re.split(r"\?\**", line, maxsplit=1)[-1] if "?" in line else ""
            if words(answer) < 2:
                problems.append(f"Team feedback: no answer to the '{q}' question")
    if problems:
        _fail(str(path.relative_to(REPO)), problems)
    record, note = load_record(folder)
    report.note(f"{EX}: {note}")


def test_self_assessment():
    path = started(EX) / "self-assessment.md"
    text = need(path, f"Fix: python run.py start {EX} creates it from course/templates/self-assessment.md.")
    n = words(" ".join(l for s in md.sections(text) for l in md.own_words(s, template("self-assessment.md"))))
    if not md.sections(text):
        n = words(md.strip_comments(text))
    if not 50 <= n <= 300:
        pytest.fail(f"{path.relative_to(REPO)}: {n} words; expected 50 to 300.", pytrace=False)
