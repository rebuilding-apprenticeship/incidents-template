// node --experimental-strip-types src/main.ts serve --port 8080 | worker [--once] [--now <instant>] | migrate

import { parseArgs } from "node:util";

import * as clock from "./clock.ts";
import * as config from "./config.ts";
import * as db from "./db.ts";

async function main(argv: string[]): Promise<number> {
  const [command, ...rest] = argv;
  const { values } = parseArgs({
    args: rest,
    options: {
      host: { type: "string", default: "127.0.0.1" },
      port: { type: "string", default: "8080" },
      once: { type: "boolean", default: false },
      now: { type: "string" },
    },
  });
  const settings = config.load();

  if (command === "serve") {
    const { createApp } = await import("./app.ts");
    const app = await createApp(settings);
    await app.listen({ host: values.host, port: Number(values.port) });
    const stop = () => app.close().then(() => process.exit(0));
    process.on("SIGTERM", stop);
    process.on("SIGINT", stop);
    return -1; // keep running
  }
  if (command === "migrate") {
    console.log(JSON.stringify({ applied: await db.migrate(settings.databaseUrl) }));
    return 0;
  }
  if (command !== "worker") {
    console.error("usage: main.ts serve [--host H] [--port N] | worker [--once] [--now <instant>] | migrate");
    return 2;
  }

  const w = await import("./worker.ts");
  await db.migrate(settings.databaseUrl);
  const pool = db.makePool(settings.databaseUrl, 2);
  try {
    if (values.once) {
      const now = values.now ? clock.parseInstant(values.now) : undefined;
      console.log(JSON.stringify(await w.runOnce(pool, settings, now)));
    } else {
      await w.runForever(pool, settings);
    }
  } finally {
    await pool.end();
  }
  return 0;
}

main(process.argv.slice(2)).then(
  (code) => {
    if (code >= 0) process.exit(code);
  },
  (e) => {
    console.error(e?.stack ?? e);
    process.exit(1);
  },
);
