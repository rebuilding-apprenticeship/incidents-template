# INC-07 ★ · Gate: incident commander on an unseen L3 game day

**AI policy: ON during the response (Ops may use the agent; the IC may ask Ops to); OFF for the postmortem and the gate Q&A** · ~6 hours (game day + postmortem + Q&A) · Competencies: C5 ownership, C6 communication, C1 mental models, C3 verification

## Why no tools for the postmortem and the Q&A

The value is in doing the reasoning yourself. A model will write a plausible postmortem; it will not know what *your* team believed at 14:32 and why. The Q&A is about your decisions, and only you made them.

Nobody checks whether you used AI. If you do, the only person who loses is you.

## Brief

> You are IC for a game day on a system you know (`tally`, or a cohort `OWN` service). The scenario is one you haven't seen. Lead the response. Within 3 working days, write the postmortem. Then a 20-minute conversation with two seniors about your decisions.

This is the track gate. It certifies that you can be trusted in a real incident's channel.

Before you take it you need:

- INC-03 done at least once as IC;
- at least one INC-04 postmortem rated 3 or more on the rubric.

Your mentor schedules it. The scenario comes from the private gate pool: L3 scenarios that aren't published to learners. L3 means a compound failure (two interacting causes, or a cause far from the symptom), at least one red herring, and an obvious mitigation that makes things worse. The facilitator hands the host a sealed token; nobody on the team has seen the scenario. There are no time outs for coaching in the gate.

The game day runs like INC-03 (see course/briefs/INC-03.md): in the host's codespace against `tally` (the curriculum says `ref-shop`), with the facilitator on a call, and a team of peers in the other roles. Two seniors take part: one observes the game day; both read your postmortem and both join the Q&A.

If you don't pass, you retake it on a different unseen scenario, at least 2 weeks later.

## Material

As for INC-03: `course/templates/ic-checklist.md`, `course/templates/severity.md`, `course/templates/timeline.md`, `course/templates/roles-log.md`, `course/templates/postmortem.md`, `course/templates/postmortem-rubric.md`, `course/primer/how-to-investigate.md`, `course/tally/README.md`, `course/gameday/README.md`.

`python run.py start INC-07` creates `INC-07/timeline.md`, `INC-07/roles.md` and `INC-07/postmortem.md`. After the response the host runs `python run.py record INC-07`.

## Deliverables

- `INC-07/timeline.md`: the scribe's cleaned timeline
- `INC-07/roles.md`: who held which role
- `INC-07/postmortem.md`: your postmortem, within 3 working days of the game day
- `INC-07/run-record.json`: the run record

## What the checks verify

Run `python run.py check INC-07`. The same structural checks as INC-03:

1. a timeline (date, time zone, at least 5 typed rows in order) with a severity declared in it;
2. an IC named in the roles log, plus names for Comms, Scribe and Ops, and the IC as the postmortem's author;
3. the postmortem's structure: header fields, all ten sections in your words, a timeline of at least 5 timed and sourced rows, at least two contributing factors, action items each with an action, type, named owner and due date.

They report, without passing or failing:

- time from injection to mitigation, and against the scenario's calibrated median if the run record carries one;
- un-approved actions, and un-approved actions by different people close together;
- whether the postmortem was filed within 3 working days of the game day (from the date of the commit that last changed it, or today if it has uncommitted changes).

## What they can't judge

The gate decision. It is human: two seniors rate you independently and then agree. You pass with 3 or more on ownership (C5) and communication (C6) from both, and 3 or more overall on the postmortem rubric.

## Submitting

`python run.py submit INC-07` within 3 working days of the game day, then open the pull request it prints and mark INC-07 submitted on the website. Your mentor then books the Q&A.
