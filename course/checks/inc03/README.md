# INC-03 checks

Run with `python run.py check INC-03`.

| Check | What it verifies |
|---|---|
| `test_timeline` | `timeline.md` has a date, a time zone, and at least 5 typed rows in order |
| `test_severity_declared` | a severity (SEV1 to SEV4) is declared in the timeline |
| `test_roles_name_an_ic` | `roles.md` names an IC, and someone for Comms, Scribe and Ops |
| `test_postmortem_structure` | `postmortem.md` has the header fields, all ten sections in your words, a sourced timeline of at least 5 rows in order, at least two contributing factors, and action items with action, type, owner and due date |
| `test_ic_wrote_the_postmortem` | the postmortem's author is the IC from the roles log |

**Reported, not pass/fail:** minutes from injection to the first severity declaration and the first mitigation entry; actions with no decision in the 5 minutes before them; un-approved actions by different people within 2 minutes of each other; the longest gap in the timeline. Phrases that often carry blame ("should have", "failed to", "human error", …) produce a review prompt.

**Cannot judge:** the quality of your decisions, your causal reasoning, blamelessness in substance. The observer sheet, the hot debrief and the postmortem rubric cover these.
