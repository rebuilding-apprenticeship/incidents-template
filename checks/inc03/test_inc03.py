"""INC-03 · Incident commander (supported)

What these checks verify:
  1. INC-03/timeline.md: date, time zone, at least 5 typed rows in time order, and a severity
     (SEV1 to SEV4) declared in it.
  2. INC-03/roles.md names an IC, and someone for Comms, Scribe and Ops; the IC is the
     postmortem's author.
  3. INC-03/postmortem.md has the template's structure: header fields, all ten sections in your
     words, a timeline of at least 5 timed and sourced rows, at least two contributing factors,
     action items each with an action, type, named owner and due date.

Reported, not pass/fail: time from injection to the first severity declaration and the first
mitigation entry; actions with no decision recorded in the 5 minutes before them; un-approved
actions by different people close together. Phrases that often carry blame produce a review prompt.

What they cannot judge (the observer, the debrief and your mentor will): the quality of your
decisions, your causal reasoning, and whether the postmortem is blameless in substance.
"""

from __future__ import annotations

from harness import ic

EX = "INC-03"


def test_timeline():
    ic.check_timeline(EX)


def test_severity_declared():
    ic.check_severity(EX)


def test_roles_name_an_ic():
    ic.roles(EX)


def test_postmortem_structure():
    ic.check_postmortem(EX)


def test_ic_wrote_the_postmortem():
    ic.check_ic_is_author(EX)
