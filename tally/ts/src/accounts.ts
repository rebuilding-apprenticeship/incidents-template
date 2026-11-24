// Accounts: creation, lookup, balance.

import * as clock from "./clock.ts";
import { isAdmin, type Principal } from "./auth.ts";
import type { Queryable } from "./db.ts";
import { badRequest, forbidden, notFound } from "./errors.ts";
import { ledger } from "./ledger.ts";
import { minorUnits } from "./money.ts";

export const MAX_DISPLAY_NAME = 64;

/** NFC-normalised, trimmed, 1 to 64 characters (code points, not bytes). */
export function normalizeDisplayName(value: unknown): string {
  if (typeof value !== "string") throw badRequest("invalid_display_name", "display_name must be a string");
  const name = value.normalize("NFC").trim();
  const length = [...name].length;
  if (length < 1 || length > MAX_DISPLAY_NAME) {
    throw badRequest("invalid_display_name", `display_name must be 1 to ${MAX_DISPLAY_NAME} characters`);
  }
  return name;
}

export async function createAccount(conn: Queryable, principal: Principal, payload: any, now: Date) {
  const currency = payload.currency;
  if (typeof currency !== "string") throw badRequest("invalid_currency", "currency is required");
  minorUnits(currency);
  const name = normalizeDisplayName(payload.display_name);

  const owner = "owner" in payload ? payload.owner : principal.owner;
  const overdraft = "overdraft_limit" in payload ? payload.overdraft_limit : 0;
  if (typeof overdraft !== "number" || !Number.isSafeInteger(overdraft) || overdraft < 0) {
    throw badRequest("invalid_overdraft_limit", "overdraft_limit must be a non-negative whole number");
  }
  if (!isAdmin(principal) && (owner !== principal.owner || overdraft !== 0)) {
    throw forbidden("only an admin can open accounts for others or with an overdraft");
  }
  if (typeof owner !== "string" || !owner) throw badRequest("invalid_owner", "owner must be a non-empty string");

  const { rows } = await conn.query(
    "INSERT INTO accounts (id, owner, currency, display_name, overdraft_limit, created_at) " +
      "VALUES ($1, $2, $3, $4, $5, $6) RETURNING *",
    [ledger.newId("acc"), owner, currency, name, overdraft, now],
  );
  return toJson(rows[0]);
}

export async function getAccount(conn: Queryable, accountId: string) {
  const { rows } = await conn.query("SELECT * FROM accounts WHERE id = $1", [accountId]);
  if (!rows.length) throw notFound("account_not_found", `no account ${accountId}`);
  return rows[0];
}

export function toJson(row: any) {
  return {
    id: row.id,
    owner: row.owner,
    currency: row.currency,
    display_name: row.display_name,
    overdraft_limit: row.overdraft_limit,
    created_at: clock.iso(row.created_at),
  };
}
