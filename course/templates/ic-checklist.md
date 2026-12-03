# Incident commander checklist

Keep this open during the game day.

```
1. Declare: "I'm IC. <name> is Comms, <name> is Scribe, <names> Ops."
2. Establish impact: who is affected, how badly? Set severity.
3. Ask: what changed? What's the fastest mitigation?
4. One hypothesis at a time. Name it. Assign someone to test it. Set a time box.
5. Approve state-changing actions explicitly.
6. Every 15 min: summarise for the team. Have Comms update stakeholders.
7. Mitigated? Confirm with the SLI, not with a feeling.
8. Declare resolved. Assign the postmortem.
```

On tally, "what changed?" starts with `python run.py ops changes`, `python run.py ops config` (compare it with `course/gameday/config/baseline.env`) and the trend lines on `python run.py status`. State-changing actions include `python run.py ops deploy`, `python run.py ops rollback`, `python run.py ops restart`, `python run.py ops config set`, `python run.py ops jobs`, `python run.py ops cache warm`, and anything you type into `python run.py ops psql` or `python run.py ops redis` that writes. Say "approved" in the channel so the scribe can record it.

Severity scale: course/templates/severity.md.
