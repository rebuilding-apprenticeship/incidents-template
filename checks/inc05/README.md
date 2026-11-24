# INC-05 checks

Run with `python run.py check INC-05`. Each analysis is checked on its own: `test_analysis[<name>]`.

| Check | What it verifies |
|---|---|
| `test_at_least_one_analysis` | there's at least one `INC-05/<name>.md` |
| `test_analysis` | the Source line names the postmortem; the five parts are in your words; at least two contributing factors; two questions; one of our scenarios named by id; at most 400 words |

**Reported, not pass/fail:** how many analyses you have against the minimum of four.

**Cannot judge:** accuracy and insight. Your mentor and the postmortem club cover these.
