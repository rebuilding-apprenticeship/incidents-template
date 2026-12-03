# Postmortem: <title>
**Date of incident:** <YYYY-MM-DD>   **Severity:** <SEV1–4>   **Duration:** <detection → resolution>
**Author:** <name>   **Reviewers:** <names>   **Status:** Draft / In review / Final

<!-- Write this yourself. AI is OFF for postmortems.
     Replace every <…> and every … with your words. Delete these comments if you like: the checks ignore them.
     Severity: see course/templates/severity.md. Status: keep one of the three words.
     The rubric your reviewer uses is course/templates/postmortem-rubric.md. -->

## 1. Summary
<!-- Three to five sentences a busy reader can stop after: what happened, who was affected,
     how badly, for how long, and what we did. -->
…

## 2. Impact
<!-- - Users affected (number or proportion, and how they experienced it)
     - SLO / error-budget impact
     - Data impact (lost, wrong, delayed?) and its status now
     - Business/stakeholder impact
     On a game day, use what `python run.py status` and the run record show: request rates, error rates,
     latency, failed transfers. "Some users" is not an impact statement. -->
- **Users affected:** …
- **SLO / error budget:** …
- **Data:** …
- **Business / stakeholders:** …

## 3. Timeline
<!-- All times in one zone (say which). Include detection, key observations, hypotheses (including
     wrong ones), decisions and who made them, mitigation, resolution.
     Start from the scribe's timeline. Every row needs a time (HH:MM is fine) and a source:
     channel, python run.py status, python run.py ops logs, python run.py ops changes, run record. At least 5 rows, in order. -->
All times in <timezone>.

| Time | Event | Source |
|---|---|---|
| … | … | … |

## 4. What happened (narrative)
<!-- The causal story in plain language. Describe what people knew and believed at each point,
     and why their actions made sense with what they knew. -->
…

## 5. Contributing factors
<!-- Not a single "root cause". For each factor: what it was, how it contributed, and why it was there.
     Consider: technical (code, config, capacity), detection (monitoring, alerts), response (tooling,
     runbooks, access), organisational (process, ownership, knowledge).
     One list item or one ### heading per factor. At least two. -->
- …

## 6. What went well
…

## 7. What was difficult
<!-- Where the system, the tools or the information made the response harder. -->
…

## 8. Agent involvement
<!-- If an AI agent wrote relevant code or helped in the response: what it contributed,
     where it helped, where it misled, and how its output was checked.
     If nobody used one, say so and say why (e.g. "None: Ops chose not to use the agent"). -->
…

## 9. Action items
<!-- Specific, owned, checkable. Type is one of prevent, detect, mitigate, process.
     Owner is a person's name, not "team". Due is a date: YYYY-MM-DD. -->
| # | Action | Type (prevent / detect / mitigate / process) | Owner | Due | Tracking link |
|---|---|---|---|---|---|
| 1 | … | … | … | … | … |

## 10. Open questions
<!-- What we still don't know. -->
…
