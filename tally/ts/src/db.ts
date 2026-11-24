// Postgres: the connection pool and migrations.

import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import pg from "pg";

// bigint and numeric (what SUM(bigint) returns) as plain numbers. Amounts stay below 2^53.
pg.types.setTypeParser(20, Number);
pg.types.setTypeParser(1700, Number);

export type Queryable = Pick<pg.PoolClient, "query">;

const MIGRATIONS = join(dirname(fileURLToPath(import.meta.url)), "..", "migrations");

/** pg understands postgresql:// URLs; libpq also takes "host=... dbname=..." strings. Accept both. */
export function connectionConfig(url: string): pg.ClientConfig {
  if (url.includes("://")) return { connectionString: url };
  const kv = Object.fromEntries([...url.matchAll(/(\w+)\s*=\s*('(?:[^'\\]|\\.)*'|\S+)/g)].map((m) => [m[1], m[2].replace(/^'|'$/g, "")]));
  return { host: kv.host, port: kv.port ? Number(kv.port) : undefined, database: kv.dbname, user: kv.user, password: kv.password };
}

export function makePool(url: string, max = 10): pg.Pool {
  return new pg.Pool({ ...connectionConfig(url), max });
}

/** Apply any migrations in migrations/ that haven't been applied yet. Returns what it applied. */
export async function migrate(url: string): Promise<string[]> {
  const applied: string[] = [];
  const client = new pg.Client(connectionConfig(url));
  await client.connect();
  try {
    await client.query("BEGIN");
    await client.query("SELECT pg_advisory_xact_lock(7461)");
    await client.query(
      "CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())",
    );
    const done = new Set((await client.query("SELECT version FROM schema_migrations")).rows.map((r) => r.version));
    for (const file of readdirSync(MIGRATIONS).filter((f) => f.endsWith(".sql")).sort()) {
      const version = file.replace(/\.sql$/, "");
      if (done.has(version)) continue;
      await client.query(readFileSync(join(MIGRATIONS, file), "utf8"));
      await client.query("INSERT INTO schema_migrations (version) VALUES ($1)", [version]);
      applied.push(version);
    }
    await client.query("COMMIT");
  } catch (e) {
    await client.query("ROLLBACK");
    throw e;
  } finally {
    await client.end();
  }
  return applied;
}

/** Run fn inside one transaction on one pooled connection. */
export async function transaction<T>(pool: pg.Pool, fn: (conn: pg.PoolClient) => Promise<T>): Promise<T> {
  const conn = await pool.connect();
  try {
    await conn.query("BEGIN");
    const result = await fn(conn);
    await conn.query("COMMIT");
    return result;
  } catch (e) {
    await conn.query("ROLLBACK");
    throw e;
  } finally {
    conn.release();
  }
}
