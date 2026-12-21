"""Tenant-scoped HTTP surface for server-bound evidence coverage contracts."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .errors import CoverageContractConflictError, CoverageContractNotFoundError
from .service import CoverageContractError, CoverageService


class CoverageContractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commitment_version_id: str = Field(min_length=1, max_length=128)
    scope_id: str = Field(min_length=1, max_length=128)
    interval_start: str = Field(min_length=1, max_length=64)
    interval_end: str = Field(min_length=1, max_length=64)
    source_ids: list[str] = Field(default_factory=list)
    expected_record_classes: list[str] = Field(default_factory=list)
    complete: bool
    completeness_assertion: str = Field(min_length=1, max_length=2000)
    source_owner_attestation_id: str | None = None
    data_watermark: str | None = None
    known_gaps: list[str] = Field(default_factory=list)


def build_coverage_router(
    service: CoverageService,
    context_dependency: Callable[[], Any],
) -> APIRouter:
    router = APIRouter()

    @router.post("/cases/{case_id}/coverage-contracts", status_code=201)
    def record_coverage_contract(
        case_id: str,
        request: CoverageContractRequest,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        try:
            return service.record(
                tenant_id=context.tenant_id,
                case_id=case_id,
                actor_id=context.actor_id,
                draft=request.model_dump(),
            )
        except CoverageContractConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except CoverageContractError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/cases/{case_id}/coverage-contracts/{coverage_contract_id}")
    def get_coverage_contract(
        case_id: str,
        coverage_contract_id: str,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        try:
            return service.get(
                tenant_id=context.tenant_id,
                case_id=case_id,
                coverage_contract_id=coverage_contract_id,
            )
        except CoverageContractNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return router
