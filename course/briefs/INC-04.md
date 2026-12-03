# INC-04 · Postmortem author

**AI policy: OFF** · ~3 hours per postmortem, at least two · Competencies: C6 communication, C1 mental models, C3 verification, C5 ownership

## Why no tools here

The value is in doing the reasoning yourself. A model will write a plausible postmortem; it will not know what *your* team believed at 14:32 and why.

Nobody checks whether you used AI. If you do, the only person who loses is you.

## Brief

> Write the postmortem for the game day you led or scribed, using the template. Be blameless: describe what people knew and why their actions made sense at the time. Find contributing factors, not a single root cause. Propose action items that are specific, owned and checkable.

You do this at least twice over the track, for two different game days on `tally`. Each one goes in its own folder. At least one must be rated 3 or more on the rubric before you can take the gate (INC-07).

Write within 3 working days of the game day, while people still remember. A second junior peer-reviews each postmortem and leaves at least three questions in the pull request; answer them, and answer your mentor's comments.

## Material

- `course/templates/postmortem.md` (curriculum §6.1) and `course/templates/postmortem-rubric.md` (§6.2, what your reviewer uses).
- The game day's timeline from the scribe, the channel log, and copies of `python run.py status` if you took them. Put them next to the postmortem if you have them.
- `course/templates/severity.md`.

`python run.py start INC-04 --name <short-name>` creates `INC-04/<today>-<short-name>/postmortem.md`. Run it again with another name for the next game day. Rename the folder to the game day's date if you start on a later day.

## Deliverables

For each game day, a folder `INC-04/<YYYY-MM-DD>-<short-name>/` with:

- `postmortem.md`: the postmortem
- `responses.md`: your answers to the peer's and your mentor's review comments, added after the review (or answer in the pull request)
- optional: `timeline.md`, `channel-log.md`, `run-record.json` and screenshots you worked from

## What the checks verify

Run `python run.py check INC-04`. For every postmortem present, the checks verify structure:

1. the header: date of incident, severity SEV1 to SEV4, duration, author, status;
2. all ten sections, with your own words beyond the template;
3. a timeline of at least 5 rows, each with a time and a source, in order;
4. at least two distinct contributing factors;
5. action items each with an action, a type (prevent, detect, mitigate or process), a named owner and a due date.

At least one postmortem is required. The output reports how many you have against the minimum of two. Phrases that often carry blame ("should have", "careless", "failed to", "human error", …) produce a review prompt at the end of the output. A prompt is not a failure: read the sentence again and decide.

## What they can't judge

Causal reasoning, whether the postmortem is blameless in substance (blame by omission passes any word list), and whether the action items would actually help. Your mentor reviews each postmortem with the rubric.

## Submitting

`python run.py submit INC-04` after each postmortem, then open (or update) the pull request it prints and mark INC-04 submitted on the website. Marking it submitted shows an annotated example postmortem.
