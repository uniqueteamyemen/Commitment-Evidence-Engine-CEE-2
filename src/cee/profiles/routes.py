"""Tenant-scoped HTTP routes for persisted profile execution."""

from __future__ import annotations

from dataclasses import MISSING, fields
from datetime import datetime
from typing import Any, Callable

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from ..schema import (
    FrozenCommitment,
    QuantityThreshold,
    SchemaValidationError,
    validate_commitment,
)
from .execution import (
    CommitmentProfileRunService,
    ProfileRunConfigurationError,
    ProfileRunInputError,
    ProfileRunIntegrityError,
)
from .export import RunExportIntegrityError, build_export_bundle
from .replay import (
    ReplayIntegrityError,
    ReplayVersionMismatchError,
    replay_stored_run,
)
from .research_execution import ResearchProfileRunService
from .runner import (
    ProfileRunnerCoverageError,
    ProfileRunnerInputContractError,
    ProfileRunnerNotFoundError,
    ProfileRunnerRegistry,
    ProfileRunnerRequiresWorkerError,
    ProfileRunnerUnavailableError,
    ProfileRunnerVersionError,
)
from ..coverage.errors import CoverageContractNotFoundError
from ..coverage.service import CoverageContractError
from ..platform import get_profile
from ..runtime.repository import (
    RunArtifactLineageError,
    RunCaseNotFoundError,
    RunEvidenceNotFoundError,
    RunNormalizationNotFoundError,
    RunInputNotFoundError,
    RunNotFoundError,
    RunStoredResultIntegrityError,
)


class CommitmentProfileRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: datetime
    commitment: dict[str, Any]
    normalization_ids: list[str] = Field(default_factory=list, max_length=500)
    input_ids: list[str] = Field(default_factory=list, max_length=500)


class GenericProfileRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: str = Field(min_length=1, max_length=160)
    profile_version: str = Field(min_length=1, max_length=40)
    as_of: datetime
    input: dict[str, Any]


def _construct_dataclass(model: type, payload: Any, *, field_name: str):
    if not isinstance(payload, dict):
        raise ValueError(f"{field_name} must be a JSON object")
    declared = {item.name: item for item in fields(model)}
    extra = set(payload) - set(declared)
    if extra:
        raise ValueError(
            f"{field_name} contains unsupported fields: {', '.join(sorted(extra))}"
        )
    missing = [
        name for name, item in declared.items()
        if name not in payload and item.default is MISSING and item.default_factory is MISSING
    ]
    if missing:
        raise ValueError(
            f"{field_name} is missing required fields: {', '.join(sorted(missing))}"
        )
    return model(**payload)


def parse_frozen_commitment(payload: Any) -> FrozenCommitment:
    if not isinstance(payload, dict):
        raise ValueError("commitment must be a JSON object")
    values = dict(payload)
    if "criterion" not in values:
        raise ValueError("commitment.criterion is required")
    values["criterion"] = _construct_dataclass(
        QuantityThreshold,
        values["criterion"],
        field_name="commitment.criterion",
    )
    commitment = _construct_dataclass(
        FrozenCommitment,
        values,
        field_name="commitment",
    )
    validate_commitment(commitment)
    return commitment


def _run_pair_payload(manifest: Any, result: Any) -> dict[str, Any]:
    stored = manifest.payload_json if isinstance(manifest.payload_json, dict) else {}
    return {
        "run_id": manifest.run_id,
        "case_id": manifest.case_id,
        "profile_id": manifest.profile_id,
        "profile_version": manifest.profile_version,
        "ruleset_version": manifest.ruleset_version,
        "as_of": manifest.as_of,
        "manifest_sha256": manifest.manifest_sha256,
        "created_at": manifest.created_at,
        "manifest": stored.get("manifest", {}),
        "result": result.output_json,
        "result_id": result.result_id,
        "profile_result_code": result.profile_result_code,
        "output_sha256": result.output_sha256,
    }


def build_profile_run_router(
    service: CommitmentProfileRunService,
    context_dependency: Callable[[], Any],
    research_service: ResearchProfileRunService | None = None,
    coverage_service: Any | None = None,
) -> APIRouter:
    router = APIRouter()
    registry = ProfileRunnerRegistry()

    def commitment_handler(
        *,
        tenant_id: str,
        case_id: str,
        as_of: datetime,
        profile_input: dict[str, Any],
        coverage_contract: Any = None,
    ) -> dict[str, Any]:
        allowed = {"commitment", "normalization_ids", "input_ids", "coverage_contract_id"}
        extra = set(profile_input) - allowed
        if extra:
            raise ProfileRunnerInputContractError(
                "commitment profile input contains unsupported fields: "
                + ", ".join(sorted(extra))
            )
        if "commitment" not in profile_input:
            raise ProfileRunnerInputContractError("commitment profile input requires commitment")
        if coverage_contract is not None:
            raise ProfileRunnerCoverageError(
                "commitment runner does not accept an externally supplied coverage object"
            )
        normalization_ids = profile_input.get("normalization_ids", [])
        input_ids = profile_input.get("input_ids", [])
        if not isinstance(normalization_ids, list):
            raise ProfileRunnerInputContractError("normalization_ids must be a list")
        if not isinstance(input_ids, list):
            raise ProfileRunnerInputContractError("input_ids must be a list")
        commitment = parse_frozen_commitment(profile_input["commitment"])

        coverage = None
        coverage_contract_id = profile_input.get("coverage_contract_id")
        if coverage_contract_id is not None:
            if coverage_service is None:
                raise ProfileRunnerUnavailableError(
                    "coverage service is not configured for this deployment"
                )
            if not isinstance(coverage_contract_id, str) or not coverage_contract_id.strip():
                raise ProfileRunnerInputContractError(
                    "coverage_contract_id must be a non-empty string"
                )
            try:
                coverage = coverage_service.resolve(
                    tenant_id=tenant_id,
                    case_id=case_id,
                    coverage_contract_id=coverage_contract_id,
                )
            except CoverageContractNotFoundError as exc:
                raise ProfileRunnerInputContractError(str(exc)) from exc
            except CoverageContractError as exc:
                raise ProfileRunnerInputContractError(str(exc)) from exc

        return service.execute(
            tenant_id=tenant_id,
            case_id=case_id,
            commitment=commitment,
            normalization_ids=normalization_ids,
            input_ids=input_ids,
            as_of=as_of,
            coverage=coverage,
        )

    registry.register(
        profile_id=service.PROFILE_ID,
        profile_version=get_profile(service.PROFILE_ID).version,
        input_contract={
            "required": ["commitment"],
            "optional": ["normalization_ids", "input_ids", "coverage_contract_id"],
            "maximum_items": 500,
            "description": "Frozen commitment plus selected normalization, input, and coverage-contract IDs.",
        },
        execution_mode="short_sync",
        coverage_policy="not_required",
        handler=commitment_handler,
    )

    if research_service is not None:
        def research_handler(
            *,
            tenant_id: str,
            case_id: str,
            as_of: datetime,
            profile_input: dict[str, Any],
            coverage_contract: Any = None,
        ) -> dict[str, Any]:
            allowed = {"claim_evidence_id", "source_evidence_id", "understanding"}
            extra = set(profile_input) - allowed
            if extra:
                raise ProfileRunnerInputContractError(
                    "research profile input contains unsupported fields: "
                    + ", ".join(sorted(extra))
                )
            claim_id = profile_input.get("claim_evidence_id")
            source_id = profile_input.get("source_evidence_id")
            if (
                not isinstance(claim_id, str) or not claim_id.strip()
                or not isinstance(source_id, str) or not source_id.strip()
            ):
                raise ProfileRunnerInputContractError(
                    "research profile input requires claim_evidence_id and source_evidence_id"
                )
            if coverage_contract is not None:
                raise ProfileRunnerCoverageError(
                    "research lexical runner does not accept an externally supplied coverage object"
                )
            return research_service.execute(
                tenant_id=tenant_id,
                case_id=case_id,
                claim_evidence_id=claim_id,
                source_evidence_id=source_id,
                as_of=as_of,
                understanding=profile_input.get("understanding"),
            )

        registry.register(
            profile_id=research_service.PROFILE_ID,
            profile_version=get_profile(research_service.PROFILE_ID).version,
            input_contract={
                "required": ["claim_evidence_id", "source_evidence_id"],
                "optional": ["understanding"],
                "description": "Two accepted evidence IDs; text is reloaded from verified extraction lineage on the server. Optional sealed claim/source understanding artifacts add a deterministic field comparison.",
            },
            execution_mode="short_sync",
            coverage_policy="not_required",
            handler=research_handler,
        )

    def execute_registered(
        *,
        case_id: str,
        profile_id: str,
        profile_version: str,
        as_of: datetime,
        profile_input: dict[str, Any],
        context: Any,
    ) -> dict[str, Any]:
        try:
            return registry.execute(
                profile_id=profile_id,
                profile_version=profile_version,
                tenant_id=context.tenant_id,
                case_id=case_id,
                as_of=as_of,
                profile_input=profile_input,
            )
        except ProfileRunnerNotFoundError as exc:
            raise HTTPException(status_code=404, detail="profile not found") from exc
        except (
            ProfileRunnerUnavailableError,
            ProfileRunnerVersionError,
            ProfileRunnerRequiresWorkerError,
            ProfileRunnerCoverageError,
        ) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ProfileRunnerInputContractError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ProfileRunConfigurationError as exc:
            raise HTTPException(status_code=503, detail="profile run software revision is not configured") from exc
        except RunCaseNotFoundError as exc:
            raise HTTPException(status_code=404, detail="case not found") from exc
        except (RunEvidenceNotFoundError, RunNormalizationNotFoundError, RunInputNotFoundError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ProfileRunInputError, SchemaValidationError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except (ProfileRunIntegrityError, RunArtifactLineageError) as exc:
            raise HTTPException(
                status_code=500,
                detail="stored profile input failed evidence or artifact integrity verification",
            ) from exc

    @router.get("/profiles")
    def list_runner_profiles() -> dict[str, Any]:
        return {"profiles": registry.describe()}

    @router.post("/cases/{case_id}/profile-runs", status_code=201)
    def execute_registered_profile(
        case_id: str,
        request: GenericProfileRunRequest,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        return execute_registered(
            case_id=case_id,
            profile_id=request.profile_id,
            profile_version=request.profile_version,
            as_of=request.as_of,
            profile_input=request.input,
            context=context,
        )

    @router.post("/cases/{case_id}/runs", status_code=201)
    def execute_commitment_profile(
        case_id: str,
        request: CommitmentProfileRunRequest,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        return execute_registered(
            case_id=case_id,
            profile_id=service.PROFILE_ID,
            profile_version=get_profile(service.PROFILE_ID).version,
            as_of=request.as_of,
            profile_input={
                "commitment": request.commitment,
                "normalization_ids": request.normalization_ids,
                "input_ids": request.input_ids,
            },
            context=context,
        )

    @router.get("/cases/{case_id}/runs")
    def list_profile_runs(
        case_id: str,
        limit: int = Query(default=100, ge=1, le=250),
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        try:
            pairs = service.repository.list_runs(
                tenant_id=context.tenant_id,
                case_id=case_id,
                limit=limit,
            )
        except RunCaseNotFoundError as exc:
            raise HTTPException(status_code=404, detail="case not found") from exc
        return {
            "case_id": case_id,
            "limit": limit,
            "total": len(pairs),
            "results": [
                {
                    "run_id": manifest.run_id,
                    "profile_id": manifest.profile_id,
                    "profile_version": manifest.profile_version,
                    "ruleset_version": manifest.ruleset_version,
                    "as_of": manifest.as_of,
                    "created_at": manifest.created_at,
                    "manifest_sha256": manifest.manifest_sha256,
                    "profile_result_code": result.profile_result_code,
                    "output_sha256": result.output_sha256,
                }
                for manifest, result in pairs
            ],
        }

    @router.get("/cases/{case_id}/runs/{run_id}")
    def get_profile_run(
        case_id: str,
        run_id: str,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        try:
            manifest, result = service.repository.get_run(
                tenant_id=context.tenant_id,
                case_id=case_id,
                run_id=run_id,
            )
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail="run not found") from exc
        except RunStoredResultIntegrityError as exc:
            raise HTTPException(status_code=500, detail="stored run failed manifest or result integrity verification") from exc
        return _run_pair_payload(manifest, result)

    @router.get("/cases/{case_id}/runs/{run_id}/export")
    def export_profile_run(
        case_id: str,
        run_id: str,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        try:
            manifest, result = service.repository.get_run(
                tenant_id=context.tenant_id,
                case_id=case_id,
                run_id=run_id,
            )
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail="run not found") from exc
        except RunStoredResultIntegrityError as exc:
            raise HTTPException(status_code=500, detail="stored run failed manifest or result integrity verification") from exc
        try:
            return build_export_bundle(manifest, result)
        except RunExportIntegrityError as exc:
            raise HTTPException(status_code=500, detail="stored run export failed integrity verification") from exc

    @router.post("/cases/{case_id}/runs/{run_id}/replay")
    def replay_profile_run(
        case_id: str,
        run_id: str,
        context: Any = Depends(context_dependency),
    ) -> dict[str, Any]:
        try:
            manifest, result = service.repository.get_run(
                tenant_id=context.tenant_id,
                case_id=case_id,
                run_id=run_id,
            )
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail="run not found") from exc
        except RunStoredResultIntegrityError as exc:
            raise HTTPException(status_code=500, detail="stored run failed manifest or result integrity verification") from exc
        try:
            return replay_stored_run(manifest, result)
        except ReplayVersionMismatchError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ReplayIntegrityError as exc:
            raise HTTPException(status_code=500, detail="stored run replay failed integrity verification") from exc

    return router
