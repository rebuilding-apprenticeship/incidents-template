# INC-02 checks

Run with `python run.py check INC-02`. Both roles must pass; each check's name says which role it's about.

| Check | What it verifies |
|---|---|
| `test_scribe_raw_timeline` | `scribe/timeline-raw.md` has at least 10 timed lines |
| `test_scribe_clean_timeline` | `scribe/timeline.md` has a date and time zone, a `Time · Who · Type · Event · Source` table with at least 8 rows in order, each with a valid type |
| `test_scribe_one_entry_per_ten_minutes` | no 10-minute gap without an entry, from the injection (with the run record) or your first entry, to your last |
| `test_scribe_captured_hypotheses_decisions_actions` | at least one hypothesis, one decision and one action |
| `test_comms_updates_have_the_four_fields` | at least 3 updates, each with STATUS (from the list), Impact, What we're doing and Next update |
| `test_comms_cadence` | no more than 15 minutes between updates, and each one by the time the previous promised (2 minutes' grace) |
| `test_comms_stakeholder_questions` | the stakeholder questions section has your replies, or "None were asked." |

**Reported, not pass/fail** (needs the run records): minutes from injection to your first entry and first update.

**Cannot judge:** accuracy and clarity of the timeline and the updates. The facilitator and your mentor cover these.
