"""Tenant-scoped activity log API."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, Query

from .repository import ActivityLogRepository


def build_activity_router(
    repository: ActivityLogRepository,
    context_dependency: Callable[..., Any],
) -> APIRouter:
    router = APIRouter()

    @router.get("/activity")
    def list_activity(
        limit: int = Query(default=100, ge=1, le=250),
        offset: int = Query(default=0, ge=0),
        case_id: str | None = Query(default=None, max_length=64),
        operation: str | None = Query(default=None, max_length=255),
        target_type: str | None = Query(default=None, max_length=64),
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        rows, total = repository.list_events(
            tenant_id=context.tenant_id,
            case_id=case_id,
            operation=operation,
            target_type=target_type,
            limit=limit,
            offset=offset,
        )
        return {"total": total, "limit": limit, "offset": offset, "results": rows}

    @router.get("/cases/{case_id}/activity")
    def list_case_activity(
        case_id: str,
        limit: int = Query(default=100, ge=1, le=250),
        offset: int = Query(default=0, ge=0),
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        rows, total = repository.list_events(
            tenant_id=context.tenant_id,
            case_id=case_id,
            limit=limit,
            offset=offset,
        )
        return {
            "case_id": case_id,
            "total": total,
            "limit": limit,
            "offset": offset,
            "results": rows,
        }

    return router
