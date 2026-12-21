"""CLI for tenant backup and restore.

Usage:
    python -m cee.backup create --tenant-id tenant-1 --destination backup-dir
    python -m cee.backup restore --source backup-dir --replace-existing
"""

from __future__ import annotations

import argparse
import json
import os

from ..persistence.database import build_engine, build_session_factory
from ..storage import build_storage_from_env
from .service import TenantBackupService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Back up or restore one CEE tenant.")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--tenant-id", required=True)
    create.add_argument("--destination", required=True)
    restore = commands.add_parser("restore")
    restore.add_argument("--source", required=True)
    restore.add_argument("--tenant-id", default=None)
    restore.add_argument("--replace-existing", action="store_true")
    args = parser.parse_args(argv)

    database_url = os.environ.get("CEE_DATABASE_URL")
    if not database_url:
        parser.error("CEE_DATABASE_URL is required")
    engine = build_engine(database_url)
    try:
        service = TenantBackupService(
            session_factory=build_session_factory(engine),
            storage=build_storage_from_env(),
        )
        if args.command == "create":
            result = service.create_backup(
                tenant_id=args.tenant_id,
                destination=args.destination,
            )
        else:
            result = service.restore_backup(
                source=args.source,
                tenant_id=args.tenant_id,
                replace_existing=args.replace_existing,
            )
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
