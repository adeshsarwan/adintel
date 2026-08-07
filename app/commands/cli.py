from __future__ import annotations

import argparse
import getpass
import json
import sys

from app.config import env
from app.db.backfill import backfill
from app.db.migrations import migrate, status
from app.db.reset import reset_data
from app.db.summary import database_summary, format_database_summary
from app.db.validation import validate
from app.intelligence.story_generation_service import generate_pending_stories, generate_story
from app.intelligence.story_generator import StoryGenerationError
from app.operator_ui.auth import hash_password
from app.publishing.full_clean import VexulorPurgeError, reset_data_with_vexulor_purge
from app.publishing.github_publisher import GitPublisherError
from app.publishing.publication_service import publish_pending, publish_story


def main() -> None:
    parser = argparse.ArgumentParser(description="Publisher Intelligence v2 Beta 1")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    sub.add_parser("migration-status")
    sub.add_parser("backfill")
    sub.add_parser("validate")
    sub.add_parser("database-summary")
    generate_pending = sub.add_parser("generate-pending-stories")
    generate_pending.add_argument("--limit", type=int)
    generate_one = sub.add_parser("generate-story")
    generate_one.add_argument("--story-id", type=int, required=True)
    hash_parser = sub.add_parser("hash-password", help="Generate an ADINTEL_ADMIN_PASSWORD_HASH value")
    hash_parser.add_argument("--password", help="Password to hash; prefer --password-stdin in automation")
    hash_parser.add_argument("--password-stdin", action="store_true", help="Read password from stdin without echo")
    publish_pending_parser = sub.add_parser("publish-pending")
    publish_pending_parser.add_argument("--limit", type=int)
    publish_one = sub.add_parser("publish-story")
    publish_one.add_argument("--story-id", type=int, required=True)
    reset = sub.add_parser("reset-data", help="Truncate Publisher Intelligence development data")
    reset.add_argument("--yes", action="store_true", help="Confirm destructive reset")
    reset.add_argument("--purge-vexulor", action="store_true", help="Also purge generated Vexulor public output")
    serve = sub.add_parser("serve")
    serve.add_argument("--host", default=env("ADINTEL_HOST", "127.0.0.1"))
    serve.add_argument("--port", type=int, default=int(env("ADINTEL_PORT", "8765") or "8765"))
    serve.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    if args.command == "serve":
        import uvicorn

        uvicorn.run("app.operator_ui.app:app", host=args.host, port=args.port, reload=args.reload)
        return

    try:
        if args.command == "reset-data":
            if not args.yes:
                raise SystemExit("Refusing to reset data without --yes")
            result = reset_data_with_vexulor_purge() if args.purge_vexulor else reset_data()
        elif args.command == "database-summary":
            result = database_summary()
            print(format_database_summary(result))
            if not result["ok"]:
                raise SystemExit(2)
            return
        elif args.command == "generate-pending-stories":
            result = generate_pending_stories(limit=args.limit)
        elif args.command == "generate-story":
            result = generate_story(args.story_id)
        elif args.command == "hash-password":
            if args.password and args.password_stdin:
                raise SystemExit("Use either --password or --password-stdin, not both")
            password = sys.stdin.read().rstrip("\n") if args.password_stdin else (args.password or getpass.getpass("Password: "))
            print(hash_password(password))
            return
        elif args.command == "publish-pending":
            result = publish_pending(limit=args.limit)
        elif args.command == "publish-story":
            result = publish_story(args.story_id)
        else:
            result = {
                "migrate": migrate,
                "migration-status": status,
                "backfill": backfill,
                "validate": validate,
            }[args.command]()
    except StoryGenerationError as exc:
        raise SystemExit(str(exc)) from exc
    except (GitPublisherError, VexulorPurgeError) as exc:
        raise SystemExit(str(exc)) from exc

    print(json.dumps(result, indent=2, default=str))
    if args.command == "validate" and not result["ok"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
