"""Tenant-scoped HTTP surface for server-bound commitment approval."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .approval import CommitmentApprovalError, CommitmentApprovalService
from .repository import (
    CommitmentApprovalConflictError,
    CommitmentApprovalNotFoundError,
)


class CommitmentApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commitment: dict[str, Any] = Field(
        description="The authored commitment draft; approval identity is injected by the server."
    )


def build_commitment_router(
    service: CommitmentApprovalService,
    context_dependency: Callable[[], Any],
) -> APIRouter:
    router = APIRouter()

    @router.post("/cases/{case_id}/commitment-approvals", status_code=201)
    def approve_commitment(
        case_id: str,
        request: CommitmentApprovalRequest,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        try:
            return service.approve(
                tenant_id=context.tenant_id,
                case_id=case_id,
                actor_id=context.actor_id,
                draft=request.commitment,
            )
        except CommitmentApprovalConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CommitmentApprovalError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/cases/{case_id}/commitment-approvals/{commitment_id}/{version_id}")
    def get_commitment_approval(
        case_id: str,
        commitment_id: str,
        version_id: str,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        try:
            return service.get_approval(
                tenant_id=context.tenant_id,
                case_id=case_id,
                commitment_id=commitment_id,
                version_id=version_id,
            )
        except CommitmentApprovalNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return router
