# INC-06 · Facilitate a game day

**AI policy: ON for scenario design; OFF during facilitation** · ~6 hours (design + playtest + run + debrief) · Competencies: C1 mental models, C6 communication, C5 ownership

## Why no tools while you facilitate

Facilitating means holding back answers and reading the team, the same discipline asked of mentors. An agent can help you design and check a scenario. In the room, the judgement about when to stay quiet is yours. The self-assessment is yours too.

Nobody checks whether you used AI. If you do, the only person who loses is you.

## Brief

> Design an L2 scenario for a cohort member's `OWN` service (with their consent) or for `tally`, using the authoring template. Playtest it with your mentor. Then facilitate a game day for a team of peers: play the stakeholders, release the injects, ask questions only at checkpoints, and run the hot debrief.

(The curriculum says `ref-shop`; here it is `tally` on the game-day stack.) For `tally`, the scenario is a fault-injector config the game-day stack can run: `INC-06/scenario.json`. The steps and the primitives you can use are in `course/gameday/README.md`. Seal it into a token for the host with `python run.py seal INC-06/scenario.json` (playtest first with `python run.py try INC-06/scenario.json`); you can't play on your own scenario, so the host is a teammate.

L2 means one fault with an indirect symptom, or one fault with one red herring, where the mitigation needs an understanding of a dependency. Don't reuse a library scenario's mechanism.

Every scenario has a reset. Before the debrief, check the system is back to steady state: `python run.py status` looks like it did before injection.

## Material

- `course/templates/scenario.md` (the authoring template, curriculum §3.4) and `course/templates/scenario.json` (an empty config).
- `course/templates/debrief-notes.md` and `course/templates/self-assessment.md`.
- `course/gameday/README.md`: the stack, the primitives, sealing a token, and playing a scenario file for a playtest.
- `course/tally/README.md`.

`python run.py start INC-06` creates the four files in `INC-06/`.

## Deliverables

- `INC-06/scenario.md`: the scenario document, every row filled, including Reset
- `INC-06/scenario.json`: the fault-injector config
- `INC-06/debrief-notes.md`: notes from the hot debrief you ran, and the team's anonymous feedback
- `INC-06/self-assessment.md`: at most 300 words
- `INC-06/run-record.json`: the run record of the game day you facilitated (optional; the time report needs it)

## What the checks verify

Run `python run.py check INC-06`. The checks:

1. find the scenario document with an `## SCN-NN · Title · Ln` heading and all eight rows filled in your words, including Reset;
2. validate `scenario.json`: known primitives, required arguments, and **reversible**: every step in setup and inject that changes state has its undo in restore (config is reset, a deploy is deployed back, a filled disk is freed, a background query is terminated, a job switched on is switched off, traffic and FX go back to normal);
3. check that the document's id and level match the config's;
4. find the debrief notes (facts, feelings, findings, future, and the team's answers to the three feedback questions);
5. find a self-assessment of 50 to 300 words.

## What they can't judge

Whether the scenario is realistic and at the right level, and how you facilitated. Your mentor observes the game day, the team gives anonymous feedback, and you have a 15-minute debrief with your mentor. Whether reset really restores steady state is checked on the stack, in the playtest.

## Submitting

`python run.py submit INC-06`, then open the pull request it prints and mark INC-06 submitted on the website.
