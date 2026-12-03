# Incidents (INC)

Weeks 6–24, recurring. Nothing teaches how systems fail like watching one fail. Every two weeks
you play a **game day**: a fault is injected into a running system and a small team handles it
in defined roles while a senior plays the facilitator and the stakeholders. Every game day ends
in a blameless postmortem. The gate, INC-07, is leading the response to a scenario you haven't
seen, and explaining it in writing.

The system under test is **tally**, the wallet service from the verification track, run as a
small production-like stack in one codespace: tally's API and worker, Postgres, Redis, an FX
provider, partner webhooks, customers (a load generator), and a fault injector. They run as
ordinary processes; there is no Docker. `course/gameday/README.md` explains the stack, the
`python run.py status` dashboard and the `python run.py ops` toolbox. `course/tally/README.md` explains
tally. (The curriculum's `ref-shop` is tally here, and its `sbx-ops` sandbox is this stack.)

This is one repository for the whole track. Each exercise is a branch that you open as a pull
request for review.

## Setup (once)

**In a codespace (the default).** On your repository's GitHub page: **Code → Codespaces → Create
codespace**. Everything is installed for you in a few minutes. Then, in its terminal:

```
python run.py gameday-up --variant py     # or --variant ts: the tally whose code you'll read during games
python run.py status
```

`status` is the dashboard. Look at it while nothing is wrong: that's what normal looks like.
`python run.py status --watch` keeps it on screen; `python run.py gameday-down` stops the stack.

**On your own Mac** (optional). Install [uv](https://docs.astral.sh/uv/getting-started/installation/),
Postgres and Redis (`brew install postgresql@16 redis`; you don't need to start them, the stack runs
its own), then `python3 run.py setup` and `python3 run.py doctor`, and continue as above.

**On Windows**, the checks (`start`, `check`, `submit`) work with Python and uv installed, but the
game-day stack doesn't. Host game days in a codespace.

## How a game day runs

1. The team meets on a call. One person hosts: the stack runs in their codespace and they share
   their screen. The host is usually whoever plays Ops, so the hands on the keyboard are Ops'
   hands. Everyone else watches and works in the incident channel (a chat channel or a shared
   doc; the scribe keeps the timeline there).
2. Briefing: the facilitator shows the system and assigns roles. The host runs
   `python run.py gameday <token>` with the token the facilitator sends. Nobody is told what it does, or when.
3. Steady state: write down what normal looks like.
4. Response: detect, triage, mitigate. The facilitator plays customers and stakeholders and may
   release hints (`python run.py hint <token>`) or stakeholder actions (`python run.py act <token>`).
5. Stand-down: the IC declares it over, or the facilitator ends it. The host runs
   `python run.py reset` and `python run.py record INC-0N`, and sends the run record to anyone
   who needs it.
6. Hot debrief, then the postmortem within three working days.

A game day with only you and the facilitator works too: you hold every role.

## Working on an exercise

```
python run.py start INC-01            # creates branch inc-01 and the stubs (INC-04/05/08 also take --name …)
python run.py check INC-01            # structural checks on your deliverables
python run.py submit INC-01           # commit, push, and print the pull-request link
```

## Where your work goes

| Yours to write and edit | |
|---|---|
| `INC-01/channel-log.md`, `INC-03/postmortem.md` and the rest | your timelines, roles logs, postmortems and notes, in each exercise's folder. `python run.py start` creates them from `course/templates/` |
| `INC-04/<date>-<name>/`, `INC-05/<name>.md`, `INC-08/<name>.md` | one per game day, reading or note: `python run.py start` with `--name` creates each |
| `INC-07/run-record.json` (and the others') | the run record. `python run.py record` copies it in after the stand-down; commit it |
| `INC-06/scenario.json` | your own scenario, for the game day you facilitate |

| Leave alone | |
|---|---|
| `course/` | the programme's part: the briefs, the checks, the game-day stack (`course/gameday/`), tally (`course/tally/`), the primer and the templates. If something here looks wrong, ask; don't change it |
| `course/gameday/state/`, `.gameday/` | the running stack's data and logs, and the run record. git ignores them; `python run.py gameday-down --wipe` deletes them |
| `run.py`, `.programme/` | the commands, and what `python run.py update` uses |

`python run.py` on its own lists every command.

## Keeping up to date

Now and then the programme fixes a check or clarifies a brief. `python run.py doctor` tells you when there's something new, and `python run.py update` brings it in: it changes only files you haven't touched, commits the update on `main`, and merges it into the branch you're on. Your code and write-ups are never changed; if a file you've edited also changed in the programme, it's left alone and listed. `python run.py update --dry-run` shows what it would do. Stop the game-day stack first (`python run.py gameday-down`), since an update can change the stack's own files.

## Exercises

| Weeks | Exercise | Brief |
|---|---|---|
| 6 | INC-01 · First game day (participant) | [course/briefs/INC-01.md](course/briefs/INC-01.md) |
| 8–12 | INC-02 · Role rotation: Scribe and Comms | [course/briefs/INC-02.md](course/briefs/INC-02.md) |
| 10–14 | INC-03 · Incident commander (supported) | [course/briefs/INC-03.md](course/briefs/INC-03.md) |
| 8–24 | INC-04 · Postmortem author (at least twice) | [course/briefs/INC-04.md](course/briefs/INC-04.md) |
| 6–24 | INC-05 · Postmortem reading (at least four) | [course/briefs/INC-05.md](course/briefs/INC-05.md) |
| 22–24 | INC-06 · Facilitate a game day | [course/briefs/INC-06.md](course/briefs/INC-06.md) |
| 20–23 | INC-07 ★ · Gate: incident commander on an unseen L3 game day | [course/briefs/INC-07.md](course/briefs/INC-07.md) |
| any | INC-08 · Shadow notes (company mode only) | [course/briefs/INC-08.md](course/briefs/INC-08.md) |

Templates for every deliverable are in `course/templates/`; `course/primer/how-to-investigate.md` is the
one-page primer for your first game day.

## The rules, briefly

- **AI is on during the response** (Ops may use an agent; say every suggestion in the channel as
  a hypothesis before acting on it) and **off for postmortems, reflections and the gate Q&A.**
  Nobody checks. Writing the postmortem yourself is where most of the learning is.
- **Don't decode tokens.** They're sealed, not encrypted (`course/gameday/README.md` says how). Decoding one
  turns a game day into a demo.
- **The checks are the floor, not the grade.** They check structure: sections, timestamps, owners.
  Whether your reasoning holds is your reviewer's and facilitator's call.
- **Don't edit `course/`.** If you think something is wrong, say so in
  your pull request, or use **Flag** on the exercise page of the website.
