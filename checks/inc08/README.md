# INC-08 checks

Run with `python run.py check INC-08`. Each note is checked on its own: `test_note[<name>]`.

| Check | What it verifies |
|---|---|
| `test_at_least_one_note` | there's at least one `INC-08/<name>.md` |
| `test_note` | Kind, date of the incident or meeting, and date written (not before it); the four parts in your words; a question asked; at most 300 words |

**Reported, not pass/fail:** how many notes you have against the minimum of three; notes written more than 2 working days after the event.

**Cannot judge:** content. Your mentor reads each note.
