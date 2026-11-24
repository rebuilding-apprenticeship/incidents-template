// Redis: the balance cache and the rate-limit counters.

import type { Redis } from "ioredis";

export class BalanceCache {
  client: Redis;
  prefix: string;
  ttl: number;

  constructor(client: Redis, prefix: string, ttlSeconds: number) {
    this.client = client;
    this.prefix = prefix;
    this.ttl = ttlSeconds;
  }

  key(accountId: string): string {
    return `${this.prefix}balance:${accountId}`;
  }

  async get(accountId: string): Promise<number | null> {
    const raw = await this.client.get(this.key(accountId));
    return raw === null ? null : JSON.parse(raw).balance;
  }

  async put(accountId: string, balance: number): Promise<void> {
    await this.client.set(this.key(accountId), JSON.stringify({ balance }), "EX", this.ttl);
  }

  async invalidate(...accountIds: string[]): Promise<void> {
    if (accountIds.length) await this.client.del(...accountIds.map((a) => this.key(a)));
  }
}

/** Fixed one-minute windows, counted per owner. */
export class RateLimiter {
  client: Redis;
  prefix: string;
  perMinute: number;

  constructor(client: Redis, prefix: string, perMinute: number) {
    this.client = client;
    this.prefix = prefix;
    this.perMinute = perMinute;
  }

  /** [allowed, seconds until the window resets] */
  async allow(owner: string): Promise<[boolean, number]> {
    const now = Date.now() / 1000;
    const window = Math.floor(now / 60);
    const key = `${this.prefix}rl:${owner}:${window}`;
    const results = await this.client.multi().incr(key).expire(key, 120).exec();
    const count = Number(results![0][1]);
    return [count <= this.perMinute, 60 - Math.floor(now % 60)];
  }
}
