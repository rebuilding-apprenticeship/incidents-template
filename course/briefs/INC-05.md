# INC-05 · Postmortem reading

**AI policy: OFF** · ~2 hours per postmortem, at least four over the track · Competencies: C2 reading, C1 mental models, C6 communication

## Why no tools here

Summarising is easy for a model; noticing what the postmortem leaves out is the skill being built.

Nobody checks whether you used AI. If you do, the only person who loses is you.

## Brief

> Read the assigned postmortem. In ≤400 words: explain the causal chain in your own words, name the contributing factors, say which one you think the authors underweighted, and list two questions you would ask them. Then: which of our scenarios is most similar, and what's different?

Your mentor assigns each postmortem from the reading list. Each analysis is discussed at the monthly postmortem club.

## Material

The reading list is on the website, tagged by failure type. Examples of what's on it:

| Postmortem | Failure type |
|---|---|
| Amazon S3 outage in us-east-1, February 2017 | operator command with a large blast radius; slow restart of a subsystem |
| GitLab.com database incident, January 2017 | data loss; backups that weren't working |
| Cloudflare outage from a WAF rule, July 2019 | config blast radius; regular-expression backtracking |
| Facebook outage, October 2021 | network config change; tools that depended on the network they were fixing |
| Roblox 73-hour outage, October 2021 | shared infrastructure under load; a hidden performance problem |

In company mode, your company may give you redacted internal postmortems instead.

Our scenarios, for the last part (the full scenarios aren't published; use the title and focus):

| Id | Scenario | Focus |
|---|---|---|
| SCN-01 | Disk full | obvious signals; mitigation vs cause |
| SCN-02 | Bad deploy | "what changed?"; rollback |
| SCN-03 | Certificate expiry | time-based failures; external dependencies |
| SCN-04 | Connection-pool exhaustion | saturation; latency vs errors |
| SCN-05 | Memory leak | slow burn; trends |
| SCN-06 | Poison message | queue semantics; retry loops |
| SCN-07 | Migration lock | database locking |
| SCN-08 | Slow dependency + retry storm | retry amplification; timeouts |
| SCN-09 | Cache that never refills | the cache as load-bearing; what a deploy changed besides code |
| SCN-10 | Clock skew | time assumptions |
| SCN-11 | Partial network partition | health checks that lie |
| SCN-12 | Noisy neighbour | shared resources |
| SCN-13 | Monitoring blind spot | when the dashboard is wrong |
| SCN-14 | Config push with delayed effect | effect separated from cause |
| SCN-15 | Gradual data corruption | wrong rather than down |
| SCN-16 | DNS / service-discovery staleness | caches beyond your code |

`python run.py start INC-05 --name <short-name>` creates `INC-05/<short-name>.md` from `course/templates/postmortem-reading.md`. Run it again with another name for each reading.

## Deliverables

- `INC-05/<short-name>.md`: one file per postmortem you read, at least four over the track

## What the checks verify

Run `python run.py check INC-05`. For every analysis present:

1. the header names the postmortem (the Source line);
2. the five parts are there and in your words: causal chain, contributing factors (at least two), what the authors underweighted, two questions, and the most similar scenario, naming one by id (SCN-01 to SCN-16);
3. at most 400 words in those five parts.

At least one analysis is required. The output reports how many you have against the minimum of four.

## What they can't judge

Accuracy and insight: whether your chain is right, and whether what you think was underweighted really was. That's your mentor's review and the postmortem club.

## Submitting

`python run.py submit INC-05` after each reading, then open (or update) the pull request it prints and mark INC-05 submitted on the website.
