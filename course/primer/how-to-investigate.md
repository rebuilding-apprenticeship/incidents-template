# How to investigate

One page. Read it before your first game day, and again before your first as IC.

## 1. Know what normal looks like

In the five minutes of steady state, write down tally's normal numbers in the channel: request rate, error rate, p99 latency for `/transfers` and `/balance`, worker queue depth, webhook delivery rate. You can't see "wrong" without "normal".

## 2. Start with the golden signals

On the dashboard (`python run.py status`), for each part of tally:

- **Latency**: how long requests take. Look at p99, not only the average.
- **Traffic**: how many requests. A sudden rise can be users, or retries.
- **Errors**: what share fails, and with which status codes.
- **Saturation**: how full something is: connection pools, queues, disk, memory.

Note which signal moved first, and where. "Errors rose" is less useful than "5xx on POST /transfers went from 0.1% to 6% at 14:31; balance reads are fine."

## 3. Ask "what changed?"

Most incidents follow a change. Check before you dig:

- `python run.py ops changes`: recent deploys, config changes, jobs switched on or off, with who and when.
- The trend lines on `python run.py status`: when did the line change, and what changed just before?
- `python run.py ops config get`: what's set now.

A change shortly before the symptoms is your first hypothesis, not your conclusion.

## 4. Mitigate first

Reducing user pain beats understanding the cause. A rollback that stops the errors is a win even if nobody knows why yet. Ask "what's the fastest safe thing that would make this better?" early, and keep asking. Then confirm it worked with the same signal that showed the problem.

## 5. Say it in the channel

Everything you look at, see, think and do goes into the incident channel, with evidence:

- an observation with a number and where you saw it: "p95 POST /transfers 2.4 s (python run.py status, tally API)";
- a log line, copied exactly: `python run.py ops logs api` output;
- a hypothesis, named: "H2: the FX dependency is slow";
- before any state-changing action, what you're about to do, and wait for the IC to approve it.

The scribe can only record what's said. Silent investigation is lost.

## 6. One hypothesis at a time

Name it. Say what evidence would confirm it and what would rule it out. Test it. Then keep it or drop it out loud: "Dropping H1: the deploy was at 13:10, errors started at 14:31." Two people chasing different hypotheses without saying so is how two people change the system at once.

If an AI agent suggests a cause, it's a hypothesis like any other. Say it in the channel before you act on it.

## Useful commands

| Command | What it's for |
|---|---|
| `python run.py ops status` | What's running, and whether it's healthy |
| `python run.py ops logs <service>` | Recent logs from one service |
| `python run.py ops changes` | What changed recently, and who changed it |
| `python run.py ops config get` | Current configuration |
| `python run.py ops jobs` | Background jobs and their state |
| `python run.py ops psql`, `python run.py ops redis` | Look inside Postgres and Redis. Read before you write |

The full list, and what each command changes, is in `course/gameday/README.md`. How tally works is in `course/tally/README.md`.
