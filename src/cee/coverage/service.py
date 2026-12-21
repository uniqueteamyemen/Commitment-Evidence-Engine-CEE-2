"""Server-bound evidence coverage contract: the reviewer approval is injected and recorded here."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from ..schema import (
    EvidenceCoverageContract,
    ReviewState,
    format_timestamp,
)
from .errors import CoverageContractConflictError, CoverageContractNotFoundError


class CoverageContractError(ValueError):
    """The coverage contract cannot be recorded or resolved."""


class CoverageService:
    def __init__(self, *, repository: Any, activity_repository: Any | None = None) -> None:
        self.repository = repository
        self.activity_repository = activity_repository

    def record(
        self,
        *,
        tenant_id: str,
        case_id: str,
        actor_id: str,
        draft: dict[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(draft, dict):
            raise CoverageContractError("coverage contract must be a JSON object")
        now = datetime.now(timezone.utc)
        coverage_contract_id = "cov-" + uuid4().hex
        payload = dict(draft)
        payload["coverage_contract_id"] = coverage_contract_id
        payload["reviewer_approval_id"] = actor_id
        payload["recorded_at"] = format_timestamp(now)
        payload["review_state"] = ReviewState.ADMITTED.value
        payload.setdefault("known_gaps", [])
        payload.setdefault("source_owner_attestation_id", None)
        payload.setdefault("data_watermark", None)
        try:
            contract = EvidenceCoverageContract(**payload)
        except (TypeError, ValueError) as exc:
            raise CoverageContractError(str(exc)) from exc

        self.repository.create(
            tenant_id=tenant_id,
            case_id=case_id,
            coverage_contract_id=contract.coverage_contract_id,
            commitment_version_id=contract.commitment_version_id,
            scope_id=contract.scope_id,
            interval_start=contract.interval_start,
            interval_end=contract.interval_end,
            source_ids=list(contract.source_ids),
            expected_record_classes=list(contract.expected_record_classes),
            complete=contract.complete,
            completeness_assertion=contract.completeness_assertion,
            source_owner_attestation_id=contract.source_owner_attestation_id,
            reviewer_approval_id=contract.reviewer_approval_id,
            data_watermark=contract.data_watermark,
            recorded_at=contract.recorded_at,
            review_state=contract.review_state.value,
            known_gaps=list(contract.known_gaps),
        )
        if self.activity_repository is not None:
            self.activity_repository.record(
                tenant_id=tenant_id,
                case_id=case_id,
                actor_id=actor_id,
                operation="coverage.recorded",
                target_type="coverage_contract",
                target_id=coverage_contract_id,
                reference=contract.commitment_version_id,
                method=None,
                route=None,
                status_code=None,
                occurred_at=contract.recorded_at,
            )
        return {"coverage_contract": contract.to_dict()}

    def get(
        self,
        *,
        tenant_id: str,
        case_id: str,
        coverage_contract_id: str,
    ) -> dict[str, Any]:
        return self.repository.get(
            tenant_id=tenant_id,
            case_id=case_id,
            coverage_contract_id=coverage_contract_id,
        )

    def resolve(
        self,
        *,
        tenant_id: str,
        case_id: str,
        coverage_contract_id: str,
    ) -> EvidenceCoverageContract:
        row = self.repository.get(
            tenant_id=tenant_id,
            case_id=case_id,
            coverage_contract_id=coverage_contract_id,
        )
        fields = {key: value for key, value in row.items() if key not in ("tenant_id", "case_id")}
        try:
            return EvidenceCoverageContract(**fields)
        except (TypeError, ValueError) as exc:
            raise CoverageContractError(
                "stored coverage contract is invalid: " + str(exc)
            ) from exc
