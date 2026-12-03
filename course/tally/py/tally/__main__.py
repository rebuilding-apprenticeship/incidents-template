"""python -m tally serve --port 8080 | worker [--once] [--now <instant>] | migrate"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from . import clock, config, db


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tally")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    worker = sub.add_parser("worker", help="run the background worker")
    worker.add_argument("--once", action="store_true", help="do one pass and print a JSON summary")
    worker.add_argument("--now", help="pretend it is this instant (a date or a timestamp with an offset)")
    sub.add_parser("migrate", help="apply database migrations")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stderr)
    settings = config.load()

    if args.command == "serve":
        import uvicorn

        from .app import create_app

        uvicorn.run(create_app(settings), host=args.host, port=args.port, log_level="warning")
        return 0
    if args.command == "migrate":
        print(json.dumps({"applied": db.migrate(settings.database_url)}))
        return 0

    from . import worker as w

    db.migrate(settings.database_url)
    pool = db.make_pool(settings.database_url, max_size=2)
    try:
        if args.once:
            now = clock.parse_instant(args.now) if args.now else None
            print(json.dumps(w.run_once(pool, settings, now)))
        else:
            w.run_forever(pool, settings)
    finally:
        pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
