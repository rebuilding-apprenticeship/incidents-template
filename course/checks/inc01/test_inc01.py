"""INC-01 · First game day (participant)

What these checks verify:
  1. INC-01/channel-log.md has a date, a time zone and your name in its header, and timed
     `- [HH:MM] name: message` lines in order.
  2. At least three of the messages are yours, and at least one cites evidence: a number, a log
     line, the status dashboard, or a python run.py ops command.
  3. INC-01/reflection.md has its three parts in your words, at most 300 words in total.

Reported, not pass/fail (needs INC-01/run-record.json): time from injection to your first message,
and to your first message that cites evidence.

What they cannot judge (the debrief and your mentor will): whether your messages helped, whether
your hypotheses followed from what you saw, and whether your reflection is honest.
"""

from __future__ import annotations

import re

import pytest

from harness import markdown as md
from harness import report
from harness import timeline as tl
from harness.repo import REPO, iso, load_record, need, started, template, words

EX = "INC-01"
EVIDENCE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|ms\b|s\b|sec|rps|req|/s\b|x\b|×)|\b[2-5]\d\d\b|\bp\d{2}\b|\./ops\b|run\.py (?:ops|status)|\bops (?:logs|status|db|psql|changes|config|disk)\b|grafana|dashboard|panel|"
    r"`[^`]{3,}`|\blogs?\b.*:|\berror\b.*\d",
    re.I,
)
PARTS = (("What I noticed first", ("noticed",)), ("What I got wrong", ("wrong",)), ("What I'd look at first next time", ("next time", "look at")))


def _channel():
    folder = started(EX)
    path = folder / "channel-log.md"
    text = need(path, "Fix: python run.py start INC-01 creates it from course/templates/channel-log.md. The template says how to export the channel.")
    f = tl.header(text)
    problems = []
    date = tl.parse_date(tl.field_value(f, "date"))
    if date is None:
        problems.append("header: 'Date' should be a date like 2026-10-05")
    tz = tl.parse_tz(tl.field_value(f, "timezone", "time zone"))
    if tz is None:
        problems.append("header: 'Timezone' should be UTC, an offset like UTC+05:30, or a name like Europe/London")
    me = tl.field_value(f, "me")
    if tl.placeholder(me):
        problems.append("header: 'Me' should be your name exactly as it appears in the channel")
        me = ""
    msgs = []
    for e in tl.line_entries(text):
        who, sep, said = e.text.partition(":")
        if not sep or not who.strip() or len(who) > 40:
            problems.append(f"line {e.line}: expected '- [HH:MM] name: message' (found {e.text[:60]!r})")
            continue
        e.cells = {"who": who.strip(" *_"), "message": said.strip()}
        msgs.append(e)
    if not msgs:
        problems.append("no timed messages. Paste the channel as '- [HH:MM] name: message' lines under ## Messages")
    problems += [f"out of order: {p}" for p in tl.order(msgs)]
    return path, date, tz, me, msgs, problems


def _mine(me, msgs):
    return [m for m in msgs if me and (md.norm(m.cells["who"]) == md.norm(me) or md.norm(m.cells["who"]).split()[:1] == md.norm(me).split()[:1])]


def test_channel_log_is_complete():
    path, *_, problems = _channel()
    if problems:
        pytest.fail(f"{path.relative_to(REPO)} has problems:\n  - " + "\n  - ".join(problems), pytrace=False)


def test_you_posted_with_evidence():
    path, date, tz, me, msgs, _ = _channel()
    if not me:
        pytest.fail(f"{path.relative_to(REPO)}: fill in 'Me' in the header, so the checks know which messages are yours.", pytrace=False)
    mine = _mine(me, msgs)
    names = sorted({m.cells["who"] for m in msgs})
    if len(mine) < 3:
        pytest.fail(
            f"{len(mine)} messages from {me!r}; expected at least 3.\n"
            f"Names in the log: {', '.join(names) or 'none'}. If one of them is you, put it in 'Me' exactly.\n"
            "If you posted less than 3 times, that's worth writing about in the reflection: what kept you quiet?",
            pytrace=False,
        )
    with_evidence = [m for m in mine if EVIDENCE.search(m.cells["message"])]
    if not with_evidence:
        pytest.fail(
            f"None of your {len(mine)} messages cites evidence.\n"
            "Expected: at least one with a number, a log line, the status dashboard, or a python run.py ops command,\n"
            "e.g. 'p95 POST /transfers 2.4 s on python run.py status'.\n"
            "A conclusion without evidence is hard for the team to trust or check.",
            pytrace=False,
        )
    record, note = load_record(started(EX))
    inj = iso(record.get("injected_at")) if record else None
    if inj and date and tz:
        at = tl.from_utc(inj, date, tz)
        report.note(f"{EX}: your first message {tl.minutes(mine[0].seconds - at)} after injection; "
                    f"first with evidence {tl.minutes(with_evidence[0].seconds - at)} after injection")
    else:
        report.note(f"{EX}: {note if not record else 'the run record has no injection time, or the header has no date and time zone'}")


def test_reflection():
    folder = started(EX)
    path = folder / "reflection.md"
    text = need(path, "Fix: python run.py start INC-01 creates it from course/templates/reflection.md.")
    secs = md.sections(text)
    tmpl = template("reflection.md")
    problems, total = [], 0
    for name, keys in PARTS:
        s = md.find(secs, *keys)
        if s is None:
            problems.append(f"no '## {name}' section")
            continue
        n = words(" ".join(md.own_words(s, tmpl)))
        total += n
        if n < 15:
            problems.append(f"'{name}' has {n} words of your own; write at least 15")
    if total > 300:
        problems.append(f"{total} words in the three parts; the limit is 300")
    if problems:
        pytest.fail(f"{path.relative_to(REPO)} has problems:\n  - " + "\n  - ".join(problems), pytrace=False)
