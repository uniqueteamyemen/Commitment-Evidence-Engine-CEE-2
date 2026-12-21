"""Pure ASGI middleware for request metrics, request ids, and activity logging."""

from __future__ import annotations

import logging
import time
from typing import Any
from uuid import uuid4

logger = logging.getLogger(__name__)

_TARGET_PARAMETERS = (
    ("run_id", "run"),
    ("contract_version_id", "matching_contract_version"),
    ("evidence_id", "evidence"),
    ("extraction_id", "extraction"),
    ("input_id", "input"),
    ("job_id", "job"),
    ("contract_id", "matching_contract"),
    ("case_id", "case"),
)
_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class ObservabilityMiddleware:
    def __init__(
        self,
        app: Any,
        *,
        metrics: Any,
        activity_repository: Any | None = None,
    ) -> None:
        self.app = app
        self.metrics = metrics
        self.activity_repository = activity_repository

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        request_id = "req-" + uuid4().hex
        status_code = 500
        self.metrics.request_started()

        async def send_with_request_id(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status", 500))
                headers = list(message.get("headers", []))
                headers.append((b"x-cee-request-id", request_id.encode("ascii")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            method = str(scope.get("method", "GET"))
            route = scope.get("route")
            route_path = str(getattr(route, "path", scope.get("path", "/")))
            self.metrics.request_finished(
                method=method,
                route=route_path,
                status_code=status_code,
                duration_seconds=time.perf_counter() - started,
            )
            self._record_activity(
                scope=scope,
                method=method,
                route_path=route_path,
                request_id=request_id,
                status_code=status_code,
            )

    def _record_activity(
        self,
        *,
        scope: dict[str, Any],
        method: str,
        route_path: str,
        request_id: str,
        status_code: int,
    ) -> None:
        if self.activity_repository is None or method not in _MUTATING_METHODS:
            return
        state = scope.get("state") or {}
        context = state.get("request_context")
        if context is None:
            return
        params = scope.get("path_params") or {}
        target_type = "route"
        target_id = f"{method} {route_path}"[:160]
        for parameter, kind in _TARGET_PARAMETERS:
            value = params.get(parameter)
            if value:
                target_type = kind
                target_id = str(value)
                break
        case_id = params.get("case_id") if params.get("case_id") else None
        try:
            self.activity_repository.record(
                tenant_id=context.tenant_id,
                case_id=str(case_id) if case_id else None,
                actor_id=context.actor_id,
                operation=f"{method} {route_path}",
                target_type=target_type,
                target_id=target_id,
                reference=request_id,
                method=method,
                route=route_path,
                status_code=status_code,
            )
        except Exception:
            logger.exception("CEE activity log write failed for %s %s", method, route_path)
