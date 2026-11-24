-- tally 1.0 schema. Amounts are integers in the currency's minor units (cents, yen, fils).

CREATE TABLE accounts (
    id              text PRIMARY KEY,
    owner           text NOT NULL,
    currency        text NOT NULL,
    display_name    text NOT NULL,
    overdraft_limit bigint NOT NULL DEFAULT 0 CHECK (overdraft_limit >= 0),
    created_at      timestamptz NOT NULL
);
CREATE INDEX accounts_owner_idx ON accounts (owner);

-- A transfer moves money between two accounts. A refund is a transfer in the other direction
-- that points at the transfer it refunds.
CREATE TABLE transfers (
    id           text PRIMARY KEY,
    kind         text NOT NULL CHECK (kind IN ('transfer', 'refund')),
    from_account text NOT NULL REFERENCES accounts (id),
    to_account   text NOT NULL REFERENCES accounts (id),
    amount       bigint NOT NULL CHECK (amount > 0),
    currency     text NOT NULL,
    reference    text,
    refund_of    text REFERENCES transfers (id),
    created_by   text NOT NULL,
    created_at   timestamptz NOT NULL
);
CREATE INDEX transfers_refund_of_idx ON transfers (refund_of) WHERE refund_of IS NOT NULL;

-- Double entry: every transfer writes one negative and one positive entry. They sum to zero.
CREATE TABLE ledger_entries (
    id          bigserial PRIMARY KEY,
    transfer_id text NOT NULL REFERENCES transfers (id),
    account_id  text NOT NULL REFERENCES accounts (id),
    amount      bigint NOT NULL CHECK (amount <> 0),
    created_at  timestamptz NOT NULL
);
CREATE INDEX ledger_entries_account_created_idx ON ledger_entries (account_id, created_at);

CREATE TABLE idempotency_keys (
    owner           text NOT NULL,
    key             text NOT NULL,
    request_hash    text NOT NULL,
    response_status int,
    response_body   jsonb,
    created_at      timestamptz NOT NULL,
    PRIMARY KEY (owner, key)
);

CREATE TABLE webhook_deliveries (
    id              bigserial PRIMARY KEY,
    owner           text NOT NULL,
    url             text NOT NULL,
    event_type      text NOT NULL,
    payload         jsonb NOT NULL,
    status          text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'delivered', 'failed')),
    attempts        int NOT NULL DEFAULT 0,
    next_attempt_at timestamptz NOT NULL,
    last_error      text,
    created_at      timestamptz NOT NULL,
    delivered_at    timestamptz
);
CREATE INDEX webhook_deliveries_due_idx ON webhook_deliveries (next_attempt_at) WHERE status = 'pending';

CREATE TABLE statements (
    account_id   text NOT NULL REFERENCES accounts (id),
    period_start timestamptz NOT NULL,
    period_end   timestamptz NOT NULL,
    body         jsonb NOT NULL,
    generated_at timestamptz NOT NULL,
    PRIMARY KEY (account_id, period_start)
);
