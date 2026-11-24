# Releases

Each folder holds the files that release changes, on top of 1.1.0. `python run.py ops deploy <version>` builds and deploys one.

## 1.1.0

Ops build of tally 1.0: /metrics, access log, audit trail, pool settings, FX quotes, finance volume report, cache warm-up, worker metrics, webhook signatures.

Files: none

## 1.1.1

Statements say when they were generated (generated_at). No behaviour change.

Files: `py/tally/statements.py`, `ts/src/statements.ts`

## 1.2.0

Statements are paginated: at most 100 entries per page, with next_cursor pointing at the first entry of the next page. Clients that don't page see the first 100 entries (PAY-231, reviewed).

Files: `py/tally/statements.py`, `ts/src/statements.ts`
