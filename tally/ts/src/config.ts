// Settings, read from the environment when the app or worker starts.

export type Settings = {
  databaseUrl: string;
  redisUrl: string;
  redisPrefix: string;
  tokensFile: string;
  rateLimitPerMinute: number;
  balanceTtlSeconds: number;
  webhookTimeoutSeconds: number;
};

export function load(): Settings {
  const env = process.env;
  return {
    databaseUrl: env.DATABASE_URL ?? "postgresql://postgres:postgres@localhost:5432/tally",
    redisUrl: env.REDIS_URL ?? "redis://localhost:6379/0",
    redisPrefix: env.TALLY_REDIS_PREFIX ?? "tally:",
    tokensFile: env.TALLY_TOKENS_FILE ?? "tokens.json",
    rateLimitPerMinute: parseInt(env.TALLY_RATE_LIMIT_PER_MINUTE ?? "600", 10),
    balanceTtlSeconds: parseInt(env.TALLY_BALANCE_TTL_SECONDS ?? "30", 10),
    webhookTimeoutSeconds: parseFloat(env.TALLY_WEBHOOK_TIMEOUT_SECONDS ?? "5"),
  };
}
