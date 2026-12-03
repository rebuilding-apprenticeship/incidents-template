# INC-02 · Role rotation: Scribe and Comms

**AI policy: ON during the response; OFF for the write-up** · ~3 hours per game day, two game days (one per role) · Competencies: C6 communication, C5 ownership

## Why no tools for the write-up

The cleaned timeline is the raw material for the postmortem. Cleaning it means deciding what mattered and what the team believed when. A model can make a timeline look tidy; it can't tell which line was the moment the team changed its mind.

Nobody checks whether you used AI. If you do, the only person who loses is you.

## Brief

You play each role once, on two different game days.

> *Scribe:* Keep a timeline of everything: observations, hypotheses, decisions, actions, each with a time and who. Afterwards, clean it into the postmortem timeline.
>
> *Comms:* Every 15 minutes, or on any change, post a status update for stakeholders: what's affected, what we're doing, when the next update will come. Handle the questions the stakeholders (the facilitator) send you.

Game days run in the host's codespace against `tally`, with the facilitator on a call (the curriculum says `ref-shop`; here it is `tally`). See course/briefs/INC-01.md for how a game day runs. The scribe writes in a doc everyone can see; Comms posts in the incident channel.

Scribe: write while it happens, even when it's messy. Don't stop writing to help debug.
Comms: no guesses about the cause in updates, and no promised time to fix. "We don't know yet; next update at 14:45" is a good update.

## Material

- `course/templates/timeline.md` and `course/templates/timeline-raw.md` (scribe), `course/templates/status-updates.md` (comms), `course/templates/severity.md`.
- `course/primer/how-to-investigate.md`, `course/tally/README.md`, `course/gameday/README.md`.

`python run.py start INC-02` creates `INC-02/scribe/` and `INC-02/comms/` with the stubs. After each game day the host runs `python run.py record INC-02 --dir INC-02/scribe` (or `DIR=INC-02/comms`), or sends you the run record to put there.

## Deliverables

- Scribe: `INC-02/scribe/timeline-raw.md` (as written), `INC-02/scribe/timeline.md` (cleaned), `INC-02/scribe/run-record.json`
- Comms: `INC-02/comms/status-updates.md` (every update as posted, plus the stakeholder questions and your replies), `INC-02/comms/run-record.json`

The run records are optional for the checks but make the time reports possible.

## What the checks verify

Run `python run.py check INC-02`. Both roles must be done for INC-02 to pass; the output says which one is missing.

Scribe:

1. the raw timeline has at least 10 timed lines;
2. the cleaned timeline has a date and time zone, a `| Time | Who | Type | Event | Source |` table, at least 8 rows, in time order, each with a valid type;
3. at least one entry per 10 minutes of the incident window (from the injection if the run record is there, otherwise from your first entry, to your last);
4. at least one hypothesis, one decision and one action.

Comms:

1. at least 3 updates, each with the four fields and a STATUS of Investigating, Identified, Mitigating, Monitoring or Resolved;
2. no gap between updates over 15 minutes (2 minutes' grace), and each update posted by the "Next update" time the one before promised (same grace);
3. a stakeholder questions section, with your replies or "None were asked."

They also report: time from injection to your first timeline entry or first update, and whether the injection time is covered.

## What they can't judge

Accuracy and clarity: whether the timeline is right, whether someone could find the key moment in 10 seconds, whether a non-engineer would understand your updates. The facilitator rates you in the debrief; your mentor reviews the artefacts.

## Submitting

`python run.py submit INC-02` when both roles are done, then open the pull request it prints and mark INC-02 submitted on the website.
