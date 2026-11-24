// Idempotency keys. A retried request with the same key gets the first response back.
//
// The key row is written in the same transaction as the side effect, so either both exist or
// neither does. A concurrent request with the same key waits on the row until the first commits.

import { createHash } from "node:crypto";

import type { Queryable } from "./db.ts";
import { badRequest, unprocessable } from "./errors.ts";

function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    const keys = Object.keys(value).sort();
    return `{${keys.map((k) => `${JSON.stringify(k)}:${canonical((value as any)[k])}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

export function requestHash(path: string, payload: object): string {
  return createHash("sha256").update(canonical({ path, body: payload })).digest("hex");
}

export function checkKey(key: string | undefined): string | null {
  if (key === undefined) return null;
  const length = [...key].length;
  if (length < 1 || length > 255) throw badRequest("invalid_idempotency_key", "Idempotency-Key must be 1 to 255 characters");
  return key;
}

/** Claim the key for this request. Returns the stored [status, body] if it was used before. */
export async function claim(conn: Queryable, owner: string, key: string, digest: string, now: Date): Promise<[number, any] | null> {
  const inserted = await conn.query(
    "INSERT INTO idempotency_keys (owner, key, request_hash, created_at) VALUES ($1, $2, $3, $4) " +
      "ON CONFLICT (owner, key) DO NOTHING RETURNING key",
    [owner, key, digest, now],
  );
  if (inserted.rowCount) return null;
  const stored = (
    await conn.query(
      "SELECT request_hash, response_status, response_body FROM idempotency_keys WHERE owner = $1 AND key = $2",
      [owner, key],
    )
  ).rows[0];
  if (stored.request_hash !== digest) {
    throw unprocessable("idempotency_key_reused", "this Idempotency-Key was used for a different request");
  }
  return [stored.response_status, stored.response_body];
}

export async function record(conn: Queryable, owner: string, key: string, status: number, body: object): Promise<void> {
  await conn.query(
    "UPDATE idempotency_keys SET response_status = $1, response_body = $2 WHERE owner = $3 AND key = $4",
    [status, JSON.stringify(body), owner, key],
  );
}
