"""INC-07 ★ · Gate: incident commander on an unseen L3 game day

What these checks verify (the same structure as INC-03):
  1. INC-07/timeline.md: date, time zone, at least 5 typed rows in time order, a severity declared.
  2. INC-07/roles.md names an IC, Comms, Scribe and Ops; the IC is the postmortem's author.
  3. INC-07/postmortem.md has the template's structure (see course/briefs/INC-07.md).

Reported, not pass/fail: time from injection to mitigation, against the scenario's calibrated
median when the run record carries one; un-approved actions and concurrent un-approved actions;
whether the postmortem was filed within 3 working days of the game day.

What they cannot judge: the gate decision. Two seniors make it, with the gate rubric.
"""

from __future__ import annotations

import datetime as dt

from harness import ic, report
from harness import timeline as tl
from harness.repo import REPO, git_date, working_days_after

EX = "INC-07"


def test_timeline():
    ic.check_timeline(EX)
    seconds, record, t = ic.mitigation_seconds(EX)
    if seconds is None:
        report.note(f"{EX}: time to mitigation not reported (needs a run record with the injection time and a timeline row mentioning mitigation)")
        return
    median = (record or {}).get("median_mitigate_minutes")
    line = f"{EX}: mitigation {tl.minutes(seconds)} after injection"
    if isinstance(median, (int, float)) and median > 0:
        line += f"; the scenario's calibrated median is {median:.0f} min ({seconds / 60 / median:.1f}× the median)"
    report.note(line)


def test_severity_declared():
    ic.check_severity(EX)


def test_roles_name_an_ic():
    ic.roles(EX)


def test_postmortem_structure():
    r = ic.postmortem(EX)
    path = REPO / EX / "postmortem.md"
    if r.date:
        filed = git_date(path)
        how = "last commit" if filed else "today (uncommitted changes)"
        filed = filed or dt.date.today()
        n = working_days_after(r.date, filed)
        report.note(f"{EX}: postmortem filed {n} working day(s) after the game day ({how}); "
                    + ("on time" if n <= 3 else "later than the 3 working days the gate asks for"))
    ic.check_postmortem(EX)


def test_ic_wrote_the_postmortem():
    ic.check_ic_is_author(EX)
