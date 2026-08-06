from __future__ import annotations

import argparse
import json

from app.db.backfill import backfill
from app.db.migrations import migrate, status
from app.db.reset import reset_data
from app.db.validation import validate


def main() -> None:
    parser = argparse.ArgumentParser(description="Publisher Intelligence v2 Beta 1")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    sub.add_parser("migration-status")
    sub.add_parser("backfill")
    sub.add_parser("validate")
    reset = sub.add_parser("reset-data", help="Truncate Publisher Intelligence development data")
    reset.add_argument("--yes", action="store_true", help="Confirm destructive reset")
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn

        uvicorn.run("app.operator_ui.app:app", host=args.host, port=args.port, reload=args.reload)
        return

    if args.command == "reset-data":
        if not args.yes:
            raise SystemExit("Refusing to reset data without --yes")
        result = reset_data()
    else:
        result = {
            "migrate": migrate,
            "migration-status": status,
            "backfill": backfill,
            "validate": validate,
        }[args.command]()

    print(json.dumps(result, indent=2, default=str))
    if args.command == "validate" and not result["ok"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
