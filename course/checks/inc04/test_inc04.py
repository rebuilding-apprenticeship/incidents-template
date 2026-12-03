"""INC-04 · Postmortem author

For every INC-04/<YYYY-MM-DD>-<short-name>/postmortem.md, these checks verify structure:
  1. The header: date of incident, severity SEV1 to SEV4, duration, author, status.
  2. All ten sections, with your own words beyond the template.
  3. A timeline of at least 5 rows, each with a time and a source, in order.
  4. At least two distinct contributing factors.
  5. Action items each with an action, a type (prevent, detect, mitigate, process), a named owner
     and a due date.

At least one postmortem is required. Reported, not pass/fail: how many you have against the
minimum of two, and how many working days after the game day each was written. Phrases that often
carry blame produce a review prompt, never a failure.

What they cannot judge (your mentor will, with course/templates/postmortem-rubric.md): causal reasoning,
blamelessness in substance, and whether the action items would help.
"""

from __future__ import annotations

import datetime as dt

import pytest

from harness import postmortem as pm
from harness import report
from harness.repo import REPO, git_date, started, template, working_days_after

EX = "INC-04"
FOUND = sorted((REPO / EX).glob("*/postmortem.md")) if (REPO / EX).is_dir() else []


def test_at_least_one_postmortem():
    folder = started(EX)
    if not FOUND:
        pytest.fail(
            f"No postmortems in {EX}/ yet.\n"
            f"Expected: {EX}/<YYYY-MM-DD>-<short-name>/postmortem.md.\n"
            f"Fix: python run.py start {EX} --name <short-name> creates one from course/templates/postmortem.md.",
            pytrace=False,
        )
    report.note(f"{EX}: {len(FOUND)} postmortem(s) of the 2 the track asks for")
    loose = [p.name for p in folder.glob("*.md")]
    if loose:
        report.note(f"{EX}: files directly in {EX}/ aren't checked ({', '.join(loose)}); each postmortem goes in its own folder")


@pytest.mark.parametrize("path", FOUND, ids=[p.parent.name for p in FOUND])
def test_postmortem_structure(path):
    rel = str(path.relative_to(REPO))
    r = pm.check(path.read_text(encoding="utf-8"), template("postmortem.md"), rel)
    for p in r.prompts:
        report.prompt(p)
    if r.date:
        filed = git_date(path) or dt.date.today()
        n = working_days_after(r.date, filed)
        if n > 3:
            report.note(f"{rel}: written {n} working days after the game day; aim for 3 while people still remember")
    if r.problems:
        pytest.fail(f"{rel} has problems:\n  - " + "\n  - ".join(r.problems)
                    + "\nFix: see course/templates/postmortem.md.", pytrace=False)
