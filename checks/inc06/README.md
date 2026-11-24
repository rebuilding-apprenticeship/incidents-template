# INC-06 checks

Run with `python run.py check INC-06`. No stack needed: the config is validated as data.

| Check | What it verifies |
|---|---|
| `test_scenario_document_complete` | `scenario.md` has a `## SCN-NN · Title · Ln` heading and all eight rows filled, including Reset |
| `test_config_valid_and_reversible` | `scenario.json` uses known primitives with the right arguments, and every state-changing setup or inject step has its undo in restore |
| `test_document_matches_config` | the document's id and level are the config's |
| `test_debrief_notes` | facts, feelings, findings and future are written up, and the three feedback questions answered |
| `test_self_assessment` | 50 to 300 words |

**Cannot judge:** whether the scenario is realistic and at the right level, how you facilitated, and whether restore really brings the stack back to steady state (that's the playtest).
