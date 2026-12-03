# INC-03 · Incident commander (supported)

**AI policy: ON during the response; OFF for the postmortem** · ~4 hours (game day + postmortem) · Competencies: C5 ownership, C6 communication, C1 mental models

## Why no tools for the postmortem

The value is in doing the reasoning yourself. A model will write a plausible postmortem; it will not know what *your* team believed at 14:32 and why.

Nobody checks whether you used AI. If you do, the only person who loses is you.

## Brief

> You are incident commander. You don't debug: you direct. Assign roles, keep the team on track, decide on mitigations, set the severity, communicate through your Comms person, and declare the incident over. Your facilitator may call one "time out" to coach you if you're stuck.

The game day runs in the host's codespace against `tally` (the curriculum says `ref-shop`), with the facilitator on a call. See course/briefs/INC-01.md for how it runs. If you're the only junior, you hold every role and the facilitator plays the stakeholders; you may debug in that case, but say in the channel when you switch from IC to Ops and back.

Afterwards, write the postmortem. As IC, you are its author.

## Material

- `course/templates/ic-checklist.md`: keep it open during the game day.
- `course/templates/severity.md`, `course/templates/timeline.md`, `course/templates/roles-log.md`, `course/templates/postmortem.md`, `course/templates/postmortem-rubric.md` (what your reviewer looks at).
- `course/primer/how-to-investigate.md`, `course/tally/README.md`, `course/gameday/README.md`.

`python run.py start INC-03` creates `INC-03/timeline.md`, `INC-03/roles.md` and `INC-03/postmortem.md`. After the response the host runs `python run.py record INC-03`.

## Deliverables

- `INC-03/timeline.md`: the scribe's cleaned timeline (get it from your scribe)
- `INC-03/roles.md`: who held which role, and any handovers
- `INC-03/postmortem.md`: your postmortem
- `INC-03/run-record.json`: the run record

## What the checks verify

Run `python run.py check INC-03`. The checks:

1. find a timeline (date, time zone, at least 5 typed rows in order) with a severity declared (SEV1 to SEV4) in it;
2. find an IC named in the roles log, plus names for Comms, Scribe and Ops, and the IC as the postmortem's author;
3. check the postmortem's structure: the header fields, all ten sections with your own words, a timeline table of at least 5 timed and sourced rows, at least two contributing factors, and action items that each have an action, a type, a named owner and a due date.

They report, without passing or failing: time from injection to the first severity declaration and to the first mitigation entry; actions with no decision recorded in the 5 minutes before them; un-approved actions by different people close together. Phrases that often carry blame ("should have", "failed to", …) produce a review prompt, never a failure.

## What they can't judge

The quality of your decisions. A senior observes the game day with the observer sheet, runs the hot debrief, and reviews your postmortem with the rubric.

## Submitting

`python run.py submit INC-03`, then open the pull request it prints and mark INC-03 submitted on the website.
