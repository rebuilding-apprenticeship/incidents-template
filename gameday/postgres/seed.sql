-- Game-day data for tally. Run once by `python run.py gameday-up` after tally has created its schema.
-- 200 wallet users (u001..u200), 20 merchants (m01..m20) with long settlement histories,
-- a treasury, and five payer accounts that stand in for card networks.
\set ON_ERROR_STOP on
SELECT EXISTS (SELECT 1 FROM accounts WHERE id = 'acc_treasury') AS seeded \gset
\if :seeded
  \echo 'already seeded'
  \quit
\endif

SET synchronous_commit = off;
SET maintenance_work_mem = '128MB';
BEGIN;
DROP INDEX IF EXISTS ledger_entries_account_created_idx;
INSERT INTO accounts (id, owner, currency, display_name, overdraft_limit, created_at)
VALUES ('acc_treasury', 'ops', 'USD', 'Treasury', 1000000000000, now());
INSERT INTO accounts (id, owner, currency, display_name, overdraft_limit, created_at)
SELECT 'acc_payer' || i, 'ops', 'USD', 'Card network ' || i, 1000000000000, now() FROM generate_series(1, 5) i;
INSERT INTO accounts (id, owner, currency, display_name, overdraft_limit, created_at)
SELECT 'acc_u' || lpad(i::text, 3, '0'), 'u' || lpad(i::text, 3, '0'), 'USD', 'Wallet ' || i, 0, now() FROM generate_series(1, 200) i;
INSERT INTO accounts (id, owner, currency, display_name, overdraft_limit, created_at)
SELECT 'acc_m' || lpad(i::text, 2, '0'), 'm' || lpad(i::text, 2, '0'), 'USD', 'Merchant settlement ' || i, 0, now() FROM generate_series(1, 20) i;

-- Funding: 10,000.00 USD to every wallet.
INSERT INTO transfers (id, kind, from_account, to_account, amount, currency, reference, created_by, created_at)
SELECT 'tr_fund_' || i, 'transfer', 'acc_treasury', 'acc_u' || lpad(i::text, 3, '0'), 1000000, 'USD', 'opening balance', 'ops', now() - interval '45 days'
  FROM generate_series(1, 200) i;

-- Merchant settlement history: card payments, interleaved across merchants, 35-95 days old.
INSERT INTO transfers (id, kind, from_account, to_account, amount, currency, reference, created_by, created_at)
SELECT 'tr_card_' || g, 'transfer', 'acc_payer' || (1 + g % 5), 'acc_m' || lpad((1 + g % 20)::text, 2, '0'),
       100 + (g * 37) % 9900, 'USD', 'card settlement', 'ops',
       now() - interval '35 days' - (g % 5184000) * interval '1 second'
  FROM generate_series(1, :merchant_payments) g;

-- Recent activity on the first 60 wallets: 150 small top-ups each in the last 30 days.
INSERT INTO transfers (id, kind, from_account, to_account, amount, currency, reference, created_by, created_at)
SELECT 'tr_top_' || u || '_' || k, 'transfer', 'acc_payer' || (1 + k % 5), 'acc_u' || lpad(u::text, 3, '0'),
       500 + k, 'USD', 'top-up', 'ops', now() - interval '29 days' + k * interval '4 hours'
  FROM generate_series(1, 60) u, generate_series(1, 150) k;

INSERT INTO ledger_entries (transfer_id, account_id, amount, created_at)
SELECT id, from_account, -amount, created_at FROM transfers
UNION ALL
SELECT id, to_account, amount, created_at FROM transfers;
CREATE INDEX ledger_entries_account_created_idx ON ledger_entries (account_id, created_at);
COMMIT;
ANALYZE;

-- Other teams' database users (they share this database server).
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reporting') THEN
    CREATE ROLE reporting LOGIN PASSWORD 'reporting';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'analyst') THEN
    CREATE ROLE analyst LOGIN PASSWORD 'analyst';
  END IF;
END $$;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO reporting, analyst;
\echo 'seeded'
