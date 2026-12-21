"""Tenant-scoped append-only activity events."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select

from ..persistence.models import ActivityEventRow
from ..schema import format_timestamp


def _clip(value: str, length: int) -> str:
    return value[:length]


class ActivityLogRepository:
    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    def record(
        self,
        *,
        tenant_id: str,
        case_id: str | None,
        actor_id: str,
        operation: str,
        target_type: str,
        target_id: str,
        reference: str,
        method: str | None,
        route: str | None,
        status_code: int | None,
        occurred_at: datetime | None = None,
    ) -> dict[str, Any]:
        now = occurred_at or datetime.now(timezone.utc)
        row = ActivityEventRow(
            activity_id="act-" + uuid4().hex,
            tenant_id=_clip(tenant_id, 64),
            case_id=_clip(case_id, 64) if case_id else None,
            actor_id=_clip(actor_id, 128),
            occurred_at=now,
            operation=_clip(operation, 255),
            target_type=_clip(target_type, 64),
            target_id=_clip(target_id, 160),
            reference=_clip(reference, 160),
            method=_clip(method, 12) if method else None,
            route=_clip(route, 512) if route else None,
            status_code=status_code,
        )
        with self._session_factory() as session, session.begin():
            session.add(row)
        return self._to_dict(row)

    def list_events(
        self,
        *,
        tenant_id: str,
        limit: int = 100,
        offset: int = 0,
        case_id: str | None = None,
        operation: str | None = None,
        target_type: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 250:
            raise ValueError("limit must be between 1 and 250")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValueError("offset must be non-negative")
        conditions = [ActivityEventRow.tenant_id == tenant_id]
        if case_id is not None:
            conditions.append(ActivityEventRow.case_id == case_id)
        if operation is not None:
            conditions.append(ActivityEventRow.operation == operation)
        if target_type is not None:
            conditions.append(ActivityEventRow.target_type == target_type)
        with self._session_factory() as session:
            total = session.execute(
                select(func.count()).select_from(ActivityEventRow).where(*conditions)
            ).scalar_one()
            rows = session.execute(
                select(ActivityEventRow)
                .where(*conditions)
                .order_by(
                    ActivityEventRow.occurred_at.desc(),
                    ActivityEventRow.activity_id.desc(),
                )
                .limit(limit)
                .offset(offset)
            ).scalars().all()
            return [self._to_dict(row) for row in rows], int(total)

    @staticmethod
    def _to_dict(row: ActivityEventRow) -> dict[str, Any]:
        return {
            "activity_id": row.activity_id,
            "tenant_id": row.tenant_id,
            "case_id": row.case_id,
            "actor_id": row.actor_id,
            "occurred_at": format_timestamp(row.occurred_at),
            "operation": row.operation,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "reference": row.reference,
            "method": row.method,
            "route": row.route,
            "status_code": row.status_code,
        }
