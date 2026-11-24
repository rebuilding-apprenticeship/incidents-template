# INC-01 checks

Run with `python run.py check INC-01`. No stack needed: the checks read your files.

| Check | What it verifies |
|---|---|
| `test_channel_log_is_complete` | `channel-log.md` has a date, a time zone and your name in the header, and `- [HH:MM] name: message` lines in time order |
| `test_you_posted_with_evidence` | at least 3 messages are yours, and at least one cites evidence (a number, a log line, the dashboard, a `python run.py ops` command) |
| `test_reflection` | `reflection.md` has its three parts, at least 15 words of your own each, at most 300 words in total |

**Reported, not pass/fail** (needs `INC-01/run-record.json`): minutes from injection to your first message and to your first message with evidence.

**Cannot judge:** whether your messages helped, whether your hypotheses followed from what you saw, and whether your reflection is honest. The hot debrief and your mentor cover these.
