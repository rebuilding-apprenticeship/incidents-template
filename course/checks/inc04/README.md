# INC-04 checks

Run with `python run.py check INC-04`. Each postmortem is checked on its own: `test_postmortem_structure[<folder>]`.

| Check | What it verifies |
|---|---|
| `test_at_least_one_postmortem` | there's at least one `INC-04/<date>-<name>/postmortem.md` |
| `test_postmortem_structure` | header (date, SEV1 to SEV4, duration, author, status); all ten sections in your words; a timeline of at least 5 rows, each timed and sourced, in order; at least two contributing factors; action items each with an action, a type (prevent, detect, mitigate, process), a named owner and a due date |

**Reported, not pass/fail:** how many postmortems you have against the minimum of two; any written more than 3 working days after its game day. Phrases that often carry blame produce a review prompt: read the sentence again and decide.

**Cannot judge:** causal reasoning, blamelessness in substance (blame by omission passes any word list), and whether the action items would help. Your mentor reviews with `course/templates/postmortem-rubric.md`.
