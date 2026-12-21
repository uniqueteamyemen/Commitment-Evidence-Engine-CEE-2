"""Operator CLI for provisioning identity records.

Usage:
    python -m cee.identity.provision create-user --username alice --password ...
    python -m cee.identity.provision ensure-tenant --tenant-id tenant-1 --name ...
    python -m cee.identity.provision grant-membership --user-id usr-... \
        --tenant-id tenant-1 --role member
"""

from __future__ import annotations

import argparse
import json
import os

from ..persistence.database import build_engine, build_session_factory
from .service import AuthService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Provision CEE identity records.")
    sub = parser.add_subparsers(dest="command", required=True)

    create_user = sub.add_parser("create-user")
    create_user.add_argument("--username", required=True)
    create_user.add_argument("--password", required=True)
    create_user.add_argument("--display-name", default=None)

    ensure_tenant = sub.add_parser("ensure-tenant")
    ensure_tenant.add_argument("--tenant-id", required=True)
    ensure_tenant.add_argument("--name", default=None)

    grant = sub.add_parser("grant-membership")
    grant.add_argument("--user-id", required=True)
    grant.add_argument("--tenant-id", required=True)
    grant.add_argument("--role", required=True)

    args = parser.parse_args(argv)
    database_url = os.environ.get("CEE_DATABASE_URL")
    if not database_url:
        parser.error("CEE_DATABASE_URL is required")
    engine = build_engine(database_url)
    try:
        service = AuthService(build_session_factory(engine))
        if args.command == "create-user":
            result = service.create_user(
                username=args.username,
                password=args.password,
                display_name=args.display_name,
            )
        elif args.command == "ensure-tenant":
            result = service.ensure_tenant(args.tenant_id, args.name)
        else:
            result = service.grant_membership(
                user_id=args.user_id,
                tenant_id=args.tenant_id,
                role=args.role,
            )
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
