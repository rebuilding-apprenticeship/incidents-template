# INC-07 checks

Run with `python run.py check INC-07`. The same structure as INC-03.

| Check | What it verifies |
|---|---|
| `test_timeline` | `timeline.md` has a date, a time zone, and at least 5 typed rows in order |
| `test_severity_declared` | a severity is declared in the timeline |
| `test_roles_name_an_ic` | `roles.md` names an IC, Comms, Scribe and Ops |
| `test_postmortem_structure` | the postmortem's structure, as in INC-03 |
| `test_ic_wrote_the_postmortem` | the author is the IC |

**Reported, not pass/fail:** minutes from injection to mitigation (and against the scenario's calibrated median when the run record has one); un-approved and concurrent un-approved actions; whether the postmortem was filed within 3 working days.

**Cannot judge:** the gate decision. Two seniors make it.
