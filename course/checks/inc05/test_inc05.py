"""INC-05 · Postmortem reading

For every analysis INC-05/<short-name>.md, these checks verify:
  1. The header names the postmortem (the Source line).
  2. The five parts are there in your words: causal chain, contributing factors (at least two),
     what the authors underweighted, two questions, and the most similar of our scenarios, named
     by id (SCN-01 to SCN-16).
  3. At most 400 words in those five parts.

At least one analysis is required. Reported, not pass/fail: how many you have against the minimum
of four.

What they cannot judge (your mentor and the postmortem club will): accuracy and insight.
"""

from __future__ import annotations

import re

import pytest

from harness import markdown as md
from harness import report
from harness import timeline as tl
from harness.repo import REPO, started, template, words

EX = "INC-05"
LIMIT = 400
FOUND = sorted((REPO / EX).glob("*.md")) if (REPO / EX).is_dir() else []
PARTS = [
    ("Causal chain", ("causal",), 25),
    ("Contributing factors", ("contributing",), 0),
    ("What the authors underweighted", ("underweight", "underplay"), 20),
    ("Two questions for the authors", ("question",), 0),
    ("Our most similar scenario", ("similar", "scenario"), 10),
]


def test_at_least_one_analysis():
    started(EX)
    if not FOUND:
        pytest.fail(
            f"No analyses in {EX}/ yet.\nFix: python run.py start {EX} --name <short-name> creates one from course/templates/postmortem-reading.md.",
            pytrace=False,
        )
    report.note(f"{EX}: {len(FOUND)} analysis(es) of the 4 the track asks for")


@pytest.mark.parametrize("path", FOUND, ids=[p.stem for p in FOUND])
def test_analysis(path):
    rel = str(path.relative_to(REPO))
    text = path.read_text(encoding="utf-8")
    tmpl = template("postmortem-reading.md")
    problems, total = [], 0
    if tl.placeholder(tl.field_value(tl.header(text), "source")):
        problems.append("header: 'Source' should name the postmortem: organisation, title, link")
    secs = [s for s in md.sections(text) if s.level >= 2]
    for name, keys, minimum in PARTS:
        s = md.find(secs, *keys)
        if s is None:
            problems.append(f"no '## {name}' section")
            continue
        mine = md.own_words(s, tmpl)
        n = words(" ".join(mine))
        total += n
        if minimum and n < minimum:
            problems.append(f"'{name}' has {n} words of your own; it needs at least {minimum}")
        seen = {l.strip() for l in md.strip_comments(tmpl).splitlines()}
        items = [i for i in md.list_items(s) if not any(i in l for l in seen)]
        if name.startswith("Contributing") and len(items) < 2:
            problems.append(f"'{name}' lists {len(items)} factor(s) as list items; it needs at least 2")
        if name.startswith("Two questions"):
            asked = [i for i in items if "?" in i]
            if len(asked) < 2:
                problems.append(f"'{name}' has {len(asked)} question(s) (list items ending in '?'); it needs 2")
        if name.startswith("Our most similar"):
            ids = re.findall(r"\bSCN-(\d{2})\b", " ".join(mine))
            if not any(1 <= int(i) <= 16 for i in ids):
                problems.append(f"'{name}' should name one of our scenarios by id, SCN-01 to SCN-16 (listed in course/briefs/INC-05.md)")
    if total > LIMIT:
        problems.append(f"{total} words in the five parts; the limit is {LIMIT}")
    if problems:
        pytest.fail(f"{rel} has problems:\n  - " + "\n  - ".join(problems), pytrace=False)
