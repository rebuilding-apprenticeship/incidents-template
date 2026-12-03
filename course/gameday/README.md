# The game-day stack

Game days run in one codespace: the host's. The host runs this stack, a senior facilitates over a
call, and the rest of the team joins the call, watches the host's screen and works in the
incident channel. Nothing is shared between machines.

```
                    loadgen (wallet users, merchant dashboards, the mobile app, finance's jobs)
                       │
                       ▼
   ops ──────────►  tally API :28080 ─────────────┐        worker (webhooks, statements)
                       │                          │              │
                       ▼                          ▼              ▼
                   Postgres :25432          Redis :26379    deps :28081/:28082
                 (tally's database;       (balance cache,   (the FX provider and
                  other teams' users too)   rate limits)      partner webhooks)

   The supervisor runs all of these and restarts any that crash. Every 5 s it also collects
   their metrics, which python run.py status shows.
```

Everything is an ordinary process: no Docker, no containers. The stack's Postgres and Redis are its
own, with their data in `course/gameday/state/`, so they never touch any other database on the machine.
Memory: about 1 GB.

## Start and stop

```
python run.py gameday-up --variant py    # or --variant ts: which tally you'll read during the game
python run.py gameday-down               # stop; data kept
python run.py gameday-down --wipe        # stop and delete the data
```

The first `gameday-up` creates the database and seeds it (about a minute): 200 wallets
(`u001`…`u200`), 20 merchants (`m01`…`m20`) with long settlement histories, a treasury, and the
tokens in `config/tokens.json`. After that it takes a few seconds. If the codespace was stopped,
run `gameday-up` again: the data is still there.

| What | Where |
|---|---|
| tally | http://127.0.0.1:28080 (`curl -H 'Authorization: Bearer tok-u001' 127.0.0.1:28080/accounts/acc_u001/balance`) |
| The dashboard | `python run.py status`, or `python run.py status --watch` to keep it on screen |
| Logs | `python run.py ops logs tally`, `… worker`, `… postgres` (Postgres logs statements over 1 s and lock waits) |
| The audit trail | `python run.py ops disk` shows tally's log volume; tally writes `audit.log` there |
| tally's code | `course/tally/` (the version that's deployed: `python run.py ops status`; what each release changed: `course/tally/releases/CHANGELOG.md`) |

The load generator is the system's customers. It runs all the time at a steady rate, and its own
view of success and failure (the "Customers" rows of the dashboard) is the closest thing to what
users feel.

## The dashboard: `python run.py status`

One screen, refreshed every 5 s with `--watch`:

- **Customers**: requests per second that worked, got a 4xx, or failed (5xx, timeouts, refused
  connections), and how slow they were (p95), for each kind of customer, over the last minute.
- **tally API**: requests, 5xx, 4xx and p95 latency per route.
- **tally, worker, database, FX provider**: the connection pool, the cache hit rate, space on the
  log volume, worker restarts, the webhook outbox, lock waits and the oldest open transaction.
- **Trend lines** for the last 15 minutes, 30 s per character: when did it start?
- **Recent changes and recent errors.**

`python run.py ops metric <name>` shows any single metric, e.g.
`python run.py ops metric tally_http_requests_total route=/transfers`.

## The toolbox: `python run.py ops`

These are the levers tally's on-call engineer has. Run `python run.py ops help`.

| Command | |
|---|---|
| `ops status` | services, restart counts, how long each has been up, tally's version and health |
| `ops logs <service> [N] [--grep TEXT]` | last N log lines |
| `ops changes` | the change log: deploys, configuration, jobs, other teams' announced changes |
| `ops deploy <version>`, `ops rollback` | the deploy script (read it: `deploy` in `agent/stack.py`) |
| `ops restart <service>` | |
| `ops config`, `ops config set KEY=VALUE` | tally's configuration (`course/tally/README.md` lists every setting); applying it restarts tally and the worker |
| `ops jobs`, `ops jobs set <name> on/off` | scheduled jobs that call tally |
| `ops psql ["SQL"]` | tally's database (`pg_stat_activity`, `pg_locks` and friends included) |
| `ops db` | who is connected, what they're running, and who is waiting for whom |
| `ops redis <cmd>` | the cache |
| `ops cache warm` | recompute recently missed balances one at a time |
| `ops disk` | space on tally's log volume |

Every change made with `ops` goes in the change log under your name. Say what you're about to run
in the channel first; in most roles, the IC approves it.

## Running a game day (host)

```
python run.py gameday <token>     # the facilitator sends you the token over the call
python run.py gameday-status      # is it running? (it never says what, or when)
python run.py hint <token>        # a hint the facilitator releases
python run.py act <token>         # a stakeholder action, e.g. another team agreeing to pause their job
python run.py reset               # stand-down: stop the scenario, restore the baseline, check health
python run.py record INC-03       # copy the run record (armed, injected and reset times) for the checks
```

Arm the token at the start of the steady-state phase. Something will go wrong at a time only the
facilitator knows, usually within ten minutes. The runner works in the background and its log
(`state/agent.log`) says "step 2 of 3 done", never which step.

`python run.py reset` undoes everything a scenario can do, and anything you did with `ops`:
configuration and version back to baseline, jobs and traffic back to normal, other database
sessions ended, disk space freed, the FX provider back to normal, cache warmed. It then waits for
tally to answer. Run it before the hot debrief so nothing is still failing while you talk.

## How tokens work, honestly

A token is the scenario, sealed: compressed and scrambled with a key that is in
`agent/sealing.py`, plus a checksum so a mistyped token fails clearly. It is not encryption. Anyone
can decode a token, the same way anyone can decode the verification track's sealed fixtures. The
seal only keeps the scenario out of sight: it isn't in the repository, a search, your shell
history or the runner's output. If you decode one before your game day, you've turned a game day
into a demo, and you're the one who loses. The scenario files, their symptoms, hints and debriefs
stay with the facilitators.

The run record (`.gameday/record.json`) keeps the injection time sealed until you stand down.

## The fault injector

A scenario is a list of steps for the injector in `agent/faults.py`. The menu is public: knowing
that the injector *can* fill a disk tells you nothing about which game day you'll get.

| Primitive | Args | Undo |
|---|---|---|
| `config` / `config_reset` | `set {KEY: VALUE}` | `config_reset` |
| `deploy` | `version`, `by?`, `flush_cache?` | `deploy` |
| `restart`, `kill` | `service` (postgres, redis, deps, tally, worker, loadgen) | |
| `fill_disk` / `free_disk` | `leave_mb` (tally's log volume) | `free_disk` |
| `sql` | `sql`, `app_name`, `user?`, `background?` (keep the session open), `loop?`, `pause?` | `sql_terminate` |
| `sql_terminate` | `app_names` | |
| `redis` | `command` | |
| `job` | `name`, `state`, `rate?` | `job … off` |
| `traffic` | `multiplier`, `op?` (one kind: balance, merchant_balance, transfer, statement, quote) | `traffic {multiplier: 1}` |
| `fx` | `service_ms?`, `concurrency?` (the FX provider's capacity) | `fx {}` |
| `hooks` | `slow?` [owners], `delay_ms?` (those partners' webhook receivers answer slowly) | `hooks {}` |
| `changelog` | `who`, `what`, `minutes_ago?` (backdated entries are how "a config change two hours ago" works) | |

A scenario file:

```json
{"id": "SCN-NN", "title": "…", "level": "L2",
 "setup":   [{"do": "changelog", "args": {"who": "…", "what": "…", "minutes_ago": 90}}],
 "inject":  [{"at": 0, "do": "config", "args": {"set": {"TALLY_DB_POOL_SIZE": "2"}}}],
 "restore": [{"do": "config_reset", "args": {}}],
 "hints":   ["…"]}
```

`setup` runs when the token is armed, `inject` at its `at` seconds after the injection time, and
`restore` at stand-down, before the general reset. For INC-06, play your own file with
`python run.py try INC-06/scenario.json` (it validates the file first, then arms it with no delay)
and stand down with `python run.py reset`. When you facilitate, seal it for the host with
`python run.py seal INC-06/scenario.json`: it prints the token, the injection time (keep it to
yourself) and a token for each hint. Seniors use the director's console for the library's
scenarios, which aren't in this repository.

## Tally's log volume is a RAM disk

The disk-full game day needs a disk that can fill up without filling the whole machine, so tally's
log volume (`state/logvol`) is a 24 MB RAM disk. In a codespace that's a tmpfs mount, which is why
the codespace runs privileged. On a Mac it's a RAM disk under `/Volumes`, made without a password.
Anywhere else it's an ordinary folder: everything works except the disk-full scenario, which
refuses to run rather than fill your real disk. `python run.py ops disk` says which you have.

## When something goes wrong with the stack itself

- `python run.py ops status` first. A service restarting on its own is sometimes the scenario and
  sometimes the machine; the facilitator knows which.
- `python run.py doctor` checks the programs the stack needs and whether its ports are free.
- Ports used: 28080–28082, 28100, 28101, 25432 and 26379, all on 127.0.0.1.
- The supervisor's own log is `state/logs/supervisor.log`.
- To start again from nothing: `python run.py gameday-down --wipe`, then `python run.py gameday-up`.
