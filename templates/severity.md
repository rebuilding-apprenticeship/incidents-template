# Severity scale

Use this on game days (curriculum §6.3). For tally, the **main user path** is moving money and seeing it: `POST /transfers` and `GET /accounts/{id}/balance`. Secondary paths are statements, refunds and partner webhooks.

| Severity | Definition |
|---|---|
| SEV1 | Main user path unavailable, or data loss or corruption for a significant share of users |
| SEV2 | Main path degraded (errors over 5%, or latency over 5× the SLO), or a secondary path unavailable |
| SEV3 | Minor degradation; SLO at risk but not breached |
| SEV4 | No user impact; an internal issue worth recording |

Declare a severity early, in the channel, with a reason: "SEV2: transfers erroring at about 8%." You can change it later. Say so when you do, and why. The scribe writes both into the timeline.
