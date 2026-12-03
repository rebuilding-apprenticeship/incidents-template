# INC-01 · First game day (participant)

**AI policy: ON during the response; OFF for the reflection** · ~3 hours (2 h game day + 1 h reflection) · Competencies: C5 ownership, C6 communication

## Why no tools for the reflection

The reflection is about what *you* noticed, believed and got wrong. A model can write a tidy reflection about an incident it never saw. It can't tell you what you thought at 14:32, and that's the only part worth writing down.

Nobody checks whether you used AI. If you do, the only person who loses is you.

## Brief

> You're on the response team for `tally`. Something will go wrong in the next hour. Find it, reduce the damage, and tell people what's happening. Write everything you notice and do in the incident channel. Afterwards, write a short reflection.

(The curriculum runs game days on `ref-shop` in a hosted sandbox. Here the system is `tally`, the wallet and ledger service, running as a game-day stack in one person's codespace.)

How the game day runs:

- A senior facilitates over a call. One of you is the **host**: tally runs in your codespace (`python run.py gameday-up`, see `course/gameday/README.md`), and you share your screen. Everyone else watches the screen share and asks the host to run commands.
- Everyone writes in one shared **incident channel**: a chat channel or a shared doc the facilitator sets up.
- For this first game day everyone plays Ops. The facilitator is incident commander, so you can see what that role looks like.
- The facilitator gives the host a sealed scenario token. The host arms it. The fault starts at a random moment in the next 10 minutes; nobody is told when.
- After the response, the host runs `python run.py reset` and `python run.py record INC-01` (this copies the run record, which includes the injection time, into `INC-01/run-record.json`). If you weren't the host, ask the host for that file.

The rules of the game: the system is a sandbox, so be bold, but say what you're doing before you do it. Mitigate first: making things better beats understanding why. Everything you find goes in the channel.

## Material

- `course/primer/how-to-investigate.md`: one page. Read it before the game day.
- `course/tally/README.md`: how tally works. `course/gameday/README.md`: the stack, the `python run.py status` dashboard and the `python run.py ops` toolbox.
- `course/templates/severity.md`: the severity scale the facilitator will use.

`python run.py start INC-01` creates `INC-01/channel-log.md` and `INC-01/reflection.md`.

## Deliverables

- `INC-01/channel-log.md`: the whole channel, exported as `- [HH:MM] name: message` lines (the template says how), with your name in the header
- `INC-01/reflection.md`: at most 300 words: what I noticed first, what I got wrong, what I'd look at first next time
- `INC-01/run-record.json`: the run record, if the host can give it to you (it makes the time report below possible)

## What the checks verify

Run `python run.py check INC-01`. The checks:

1. find the channel log with a date, time zone and your name in the header, and timed messages in order;
2. find at least three messages from you, at least one of them with evidence (a number, a log line, the dashboard or a `python run.py ops` command);
3. find the reflection's three parts in your words, at most 300 words in total.

They also report, without passing or failing: the time from injection to your first message, and to your first message that cites evidence (needs the run record).

## What they can't judge

Whether your messages helped, whether your hypotheses followed from what you saw, and whether your reflection is honest. That's the hot debrief and your mentor's review of the reflection.

## Submitting

`python run.py submit INC-01`, then open the pull request it prints and mark INC-01 submitted on the website.
