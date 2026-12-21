"""HTTP session endpoints for production identity."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .service import AuthService, AuthenticationError, IdentityError


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=512)
    tenant_id: str = Field(min_length=1, max_length=64)
    ttl_seconds: int = Field(default=28_800, ge=60, le=604_800)


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    parts = header.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def build_auth_router(
    service: AuthService,
    context_dependency: Callable[..., Any],
) -> APIRouter:
    router = APIRouter()

    @router.post("/auth/login")
    def login(request: LoginRequest) -> dict[str, Any]:
        try:
            return service.create_session(
                username=request.username,
                password=request.password,
                tenant_id=request.tenant_id,
                ttl_seconds=request.ttl_seconds,
            )
        except AuthenticationError as exc:
            raise HTTPException(status_code=401, detail="invalid credentials") from exc
        except IdentityError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/auth/me")
    def me(context: Any = Depends(context_dependency)) -> dict[str, Any]:
        return {
            "user_id": context.actor_id,
            "tenant_id": context.tenant_id,
            "role": context.role,
        }

    @router.post("/auth/logout")
    def logout(
        request: Request,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        token = _bearer_token(request)
        if token is None:
            raise HTTPException(status_code=401, detail="authentication required")
        revoked = service.revoke_session(token)
        return {"revoked": revoked, "user_id": context.actor_id}

    return router
