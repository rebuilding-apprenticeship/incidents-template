# tally 1.1

A small wallet and ledger service, and the system you run game days against. It is tally 1.0
from the verification track (same model, same API) plus what a service needs in production:
metrics, an access log, an audit trail, an FX-rates client, a finance report and worker metrics.
`VENDOR.md` says where the copy comes from; `releases/` holds the versions you can deploy.

You don't run tally by hand here. `python run.py gameday-up` starts it with everything around it, as
ordinary processes; `course/gameday/README.md` explains the stack, the dashboard and the `python run.py ops` toolbox.

## The model

- **Money** is always an integer number of the currency's minor units: cents for USD, EUR and
  GBP; yen for JPY (no minor units); fils for KWD (three). `1234` is 12.34 USD, 1234 JPY, 1.234 KWD.
- **Accounts** belong to an owner and have one currency and an `overdraft_limit` (0 unless an
  admin sets it). A balance may go down to `-overdraft_limit` and no further.
- **Transfers** move money between two accounts in the same currency. Each one writes a row in
  `transfers` and two rows in `ledger_entries` (double entry): `-amount` on the source,
  `+amount` on the destination. The ledger always sums to zero.
- **Refunds** send some or all of a transfer back. They are transfers too (`kind = 'refund'`,
  `refund_of` set). The total refunded never exceeds the original.
- **Balances** are the sum of an account's ledger entries, cached in Redis for 30 s and
  invalidated after every transfer or refund that touches the account.
- **Auth:** `Authorization: Bearer <token>`. The tokens file maps each token to an owner and a role.
  Users act on their own accounts; admins on any.
- **Rate limit:** 600 requests per owner per minute (fixed one-minute windows in Redis), then 429.
- **Webhooks:** every transfer and refund writes an event to an outbox table in the same
  transaction, for each owner involved who has a webhook URL. The worker delivers them, retrying
  failures after 10, 20, 40, 80 s and giving up after 5 attempts. Delivery is at least once and
  **not ordered**: receivers use `X-Tally-Delivery` and the event's own timestamps, not arrival order.
- **Statements:** the worker writes one statement per account for each UTC day, once.

## API

Errors are `{"error": {"code": "...", "message": "..."}}`. Timestamps are UTC, to the millisecond,
like `2026-11-16T09:30:00.123Z`.

| Endpoint | Who | Notes |
|---|---|---|
| `POST /accounts` `{currency, display_name, owner?, overdraft_limit?}` | any user (own accounts, no overdraft); admin (anyone, any overdraft) | 201. `display_name` is NFC-normalised and trimmed, 1–64 characters. Errors: 400 `invalid_currency`, `invalid_display_name`; 403 `forbidden` |
| `POST /transfers` `{from_account, to_account, amount, currency?, reference?}` | owner of `from_account`, or admin | 201. Optional `Idempotency-Key` header (see below). Errors: 400 `invalid_amount`, `same_account`, `currency_mismatch`, `invalid_reference` (over 140 characters); 403; 404 `account_not_found`; 422 `insufficient_funds` |
| `GET /accounts/{id}/balance` | owner or admin | `{account_id, currency, balance, as_of}` |
| `GET /accounts/{id}/statement?from&to` | owner or admin | Entries with `from <= created_at < to`. `from`/`to` are dates (midnight UTC) or timestamps with an offset; default: the 30 days up to now. `{opening_balance, closing_balance, total_in, total_out, entries: [{id, transfer_id, kind, amount, counterparty, reference, created_at, balance_after}]}`. 400 `invalid_range` |
| `POST /refunds` `{transfer_id, amount, reason?}` | owner of the transfer's destination (the payee), or admin | 201 `{id, transfer_id, amount, currency, refunded_total, remaining, created_at}`. Optional `Idempotency-Key`. 404 `transfer_not_found`; 422 `refund_exceeds_transfer`, `insufficient_funds` |
| `GET /healthz` | anyone | `{"ok": true}` |

**Idempotency.** A request with an `Idempotency-Key` header (1–255 characters) is remembered per
owner, in the same transaction as the money movement. Repeating it returns the first response
(with `Idempotent-Replayed: true`) and moves no money. The same key with a different body is 422
`idempotency_key_reused`. A request that failed doesn't use up its key.

## What 1.1 adds

| Endpoint | Who | Notes |
|---|---|---|
| `GET /metrics` | anyone | Metrics in Prometheus's text format (below) |
| `GET /quotes?from=USD&to=EUR&amount=1000` | any user | Converts at the FX provider's current rate. Calls the provider with a timeout of `TALLY_FX_TIMEOUT_SECONDS` and retries `TALLY_FX_RETRIES` times at once. 503 `fx_unavailable` if every attempt fails |
| `GET /reports/volume?currency=USD&in=EUR` | admin | Daily volume for 7 days, converted at each day's historical rate. Finance's export job calls it. 404 when `TALLY_REPORTS_ENABLED=off` |
| `POST /admin/cache/warm` | admin | Recomputes, one at a time, the balances that recently missed the cache |
| `GET /debug/requests` | admin | Recent request traces, when `TALLY_REQUEST_TRACE_BUFFER=on` |

Errors added: 503 `unavailable` (no database connection within the pool timeout), 503
`balance_unavailable` (the balance query hit its statement timeout), 503 `fx_unavailable`.

**Audit trail.** Every transfer and refund is written to `TALLY_AUDIT_LOG` before its transaction
commits. If the record can't be written, the transfer fails with 500 and no money moves
(compliance requirement FIN-7). At `TALLY_AUDIT_LEVEL=trace` every request is also written there,
with its headers.

**Balances.** A cache miss computes the balance with a statement timeout of
`TALLY_BALANCE_QUERY_TIMEOUT_MS`. With `TALLY_CACHE_COALESCE=on`, concurrent misses for the same
account share one computation.

**Webhooks** carry `X-Tally-Signature: sha256=<hmac>` over `type|id|amount as decimal|currency`.

**Worker.** Runs a pass every `TALLY_WORKER_INTERVAL_SECONDS` and serves `/metrics` on
`TALLY_WORKER_METRICS_PORT`. It is crash-only: an unexpected error ends the process
(`TALLY_WORKER_EXIT_ON_ERROR=on`) and the game-day supervisor starts a new one.

## Configuration (environment)

tally 1.0's settings (`DATABASE_URL`, `REDIS_URL`, `TALLY_REDIS_PREFIX`, `TALLY_TOKENS_FILE`,
`TALLY_RATE_LIMIT_PER_MINUTE`, `TALLY_BALANCE_TTL_SECONDS`, `TALLY_WEBHOOK_TIMEOUT_SECONDS`) plus:

| Variable | Default | |
|---|---|---|
| `TALLY_DB_POOL_SIZE` | 10 | API connection pool size |
| `TALLY_DB_POOL_TIMEOUT_SECONDS` | 5 | how long a request waits for a connection |
| `TALLY_AUDIT_LOG` | `/var/log/tally/audit.log` | empty turns the audit trail off |
| `TALLY_AUDIT_LEVEL` | `info` | `trace` also records every request |
| `TALLY_FX_URL` | | the FX provider |
| `TALLY_FX_TIMEOUT_SECONDS` | 1 | per attempt |
| `TALLY_FX_RETRIES` | 3 | extra attempts after the first |
| `TALLY_FX_BREAKER` | off | open a circuit for 10 s after 5 failures in a row |
| `TALLY_REPORTS_ENABLED` | on | |
| `TALLY_BALANCE_QUERY_TIMEOUT_MS` | 2000 | |
| `TALLY_CACHE_COALESCE` | off | |
| `TALLY_REQUEST_TRACE_BUFFER` | off | |
| `TALLY_WEBHOOK_SECRET` | `dev-secret` | |
| `TALLY_WORKER_INTERVAL_SECONDS` | 1 | |
| `TALLY_WORKER_METRICS_PORT` | 0 (off) | |
| `TALLY_WORKER_EXIT_ON_ERROR` | on | |

## Metrics

API: `tally_http_requests_total{route,method,status}`, `tally_http_request_duration_seconds{route}`,
`tally_db_pool_size`, `tally_db_pool_in_use`, `tally_db_pool_waiting`, `tally_db_pool_timeouts_total`,
`tally_cache_requests_total{result}`, `tally_balance_query_timeouts_total`,
`tally_fx_requests_total{endpoint,outcome}`, `tally_audit_writes_total{result}`,
`tally_log_volume_free_bytes`, `tally_log_volume_size_bytes`, `tally_process_resident_memory_bytes`,
`tally_process_cpu_seconds_total`, `tally_process_start_time_seconds`, `tally_build_info{version}`.
Worker: `tally_worker_passes_total`, `tally_worker_pass_failures_total`,
`tally_worker_deliveries_total{result}`, `tally_worker_last_success_timestamp_seconds`.

## Code map

| | Python (`py/tally/`) | TypeScript (`ts/src/`) |
|---|---|---|
| HTTP routes | `app.py` | `app.ts` |
| metrics, audit, FX client, balance loading, traces | `ops.py` | `ops.ts` |
| accounts, transfers, refunds | `accounts.py`, `transfers.py`, `refunds.py` | same names `.ts` |
| double entry, locking | `ledger.py` | `ledger.ts` |
| idempotency keys | `idempotency.py` | `idempotency.ts` |
| statements | `statements.py` | `statements.ts` |
| cache and rate limit | `cache.py` | `cache.ts` |
| webhooks, worker | `webhooks.py`, `worker.py` | `webhooks.ts`, `worker.ts` |
| schema | `migrations/001_init.sql` | same file |
