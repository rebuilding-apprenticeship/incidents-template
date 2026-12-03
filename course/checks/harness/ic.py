"""Checks shared by the two incident-commander exercises: INC-03 (supported) and INC-07 (the gate)."""

from __future__ import annotations

from pathlib import Path

import pytest

from harness import gameday as gd
from harness import markdown as md
from harness import postmortem as pm
from harness import report
from harness import timeline as tl
from harness.repo import REPO, need, started, template


def _fail(rel: str, problems: list[str], fix: str) -> None:
    pytest.fail(f"{rel} has problems:\n  - " + "\n  - ".join(problems) + f"\n{fix}", pytrace=False)


def timeline(ex: str) -> gd.Timeline:
    folder = started(ex)
    path = folder / "timeline.md"
    need(path, f"Fix: put the scribe's cleaned timeline there (python run.py start {ex} creates it from course/templates/timeline.md).")
    t = gd.read_timeline(path, minimum=5)
    gd.with_record(t, folder)
    return t


def check_timeline(ex: str) -> None:
    t = timeline(ex)
    if t.problems:
        _fail(t.label, t.problems, "Fix: see course/templates/timeline.md for the header and the table.")
    gd.report_shape(t)


def check_severity(ex: str) -> None:
    t = timeline(ex)
    if not any(gd.SEV.search(e.text) for e in t.entries):
        pytest.fail(
            f"{t.label}: no severity declared.\n"
            "Expected: a row where the IC declares a severity, e.g. 'decision | IC declares SEV2: transfers erroring at 8%'.\n"
            "Fix: if you declared one, add the row with its time. If you didn't, say so in the postmortem; "
            "the scale is course/templates/severity.md.",
            pytrace=False,
        )


def roles(ex: str) -> dict[str, str]:
    folder = started(ex)
    path = folder / "roles.md"
    need(path, f"Fix: python run.py start {ex} creates it from course/templates/roles-log.md.")
    found, problems = gd.read_roles(path)
    if problems:
        _fail(str(path.relative_to(REPO)), problems, "Fix: fill the roles table: | Role | Name | From | To |.")
    return found


def postmortem(ex: str) -> pm.Result:
    folder = started(ex)
    path = folder / "postmortem.md"
    text = need(path, f"Fix: python run.py start {ex} creates it from course/templates/postmortem.md.")
    r = pm.check(text, template("postmortem.md"), str(path.relative_to(REPO)))
    for p in r.prompts:
        report.prompt(p)
    return r


def check_postmortem(ex: str) -> None:
    r = postmortem(ex)
    if r.problems:
        _fail(f"{ex}/postmortem.md", r.problems, "Fix: see course/templates/postmortem.md; the rubric your reviewer uses is course/templates/postmortem-rubric.md.")


def same_person(a: str, b: str) -> bool:
    a, b = md.norm(a), md.norm(b)
    return bool(a) and bool(b) and (a == b or a in b.split() or b in a.split() or a.startswith(b) or b.startswith(a))


def check_ic_is_author(ex: str) -> None:
    ic = roles(ex)["__ic__"]
    author = postmortem(ex).author
    if tl.placeholder(author):
        pytest.fail(f"{ex}/postmortem.md: the Author field is empty. As IC, you're the author: {ic}.", pytrace=False)
    if not same_person(ic, author):
        pytest.fail(
            f"The roles log names {ic!r} as IC, but the postmortem's author is {author!r}.\n"
            f"Expected: the IC writes the postmortem. Fix whichever is wrong.",
            pytrace=False,
        )


def mitigation_seconds(ex: str) -> tuple[int | None, dict | None, gd.Timeline]:
    """(seconds from injection to the first mitigation entry, run record, timeline)."""
    t = timeline(ex)
    record, _ = gd.load_record(started(ex))
    mit = next((e for e in t.entries if "mitigat" in e.text.lower() and e.kind in ("decision", "action", "observation")), None)
    if mit is None or t.injected is None:
        return None, record, t
    return mit.seconds - t.injected, record, t
