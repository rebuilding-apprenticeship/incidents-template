# Postmortem rubric

Your reviewer rates your postmortem with this rubric (curriculum §6.2). The checks only look at structure; this is what the review looks at.

| Dimension | Competency | Level 2 | Level 3 | Level 4 |
|---|---|---|---|---|
| **Summary & impact** | C6 | Vague impact ("some users") | Specific, quantified impact; summary readable alone | A stakeholder outside engineering could act on the summary |
| **Timeline** | C6, C3 | Events only, gaps | Complete, includes hypotheses and decisions | Shows the dead ends and *why* they were pursued; times sourced |
| **Causal reasoning** | C1 | Single root cause or the proximate trigger only | Multiple contributing factors with a plausible causal chain | Explains interactions between factors and why the system didn't absorb the fault |
| **Blamelessness** | C6 | Blame language or blame by implication | Describes actions in context of what was known | Turns every "someone did X" into "what made X likely" |
| **Detection & response analysis** | C3, C5 | Missing | Identifies what slowed detection and response | Proposes specific signals and quantifies the time they'd have saved |
| **Action items** | C5 | Vague ("improve monitoring"), unowned | Specific, owned, typed, dated | Prioritised by risk reduction; includes at least one that removes a class of failure |
| **Agent involvement** | C3 | Omitted where relevant | Honest account of agent contribution and checking | Draws a reusable lesson about verifying agent output |

**Overall rating** = the median across dimensions, rounded down. No dimension may be below 2 for an overall rating of 3.

INC-07 (the gate) needs an overall 3 or more. INC-07 also needs at least one INC-04 postmortem rated 3 or more first.
