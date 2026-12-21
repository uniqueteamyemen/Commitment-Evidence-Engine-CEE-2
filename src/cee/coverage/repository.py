"""Persistence for server-bound evidence coverage contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..persistence.models import CoverageContractRow
from ..schema import format_timestamp
from .errors import CoverageContractConflictError, CoverageContractNotFoundError

__all__ = [
    "CoverageContractConflictError",
    "CoverageContractNotFoundError",
    "CoverageContractRepository",
]


class CoverageContractRepository:
    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    def create(
        self,
        *,
        tenant_id: str,
        case_id: str,
        coverage_contract_id: str,
        commitment_version_id: str,
        scope_id: str,
        interval_start: datetime,
        interval_end: datetime,
        source_ids: list[str],
        expected_record_classes: list[str],
        complete: bool,
        completeness_assertion: str,
        source_owner_attestation_id: str | None,
        reviewer_approval_id: str,
        data_watermark: datetime | None,
        recorded_at: datetime,
        review_state: str,
        known_gaps: list[str],
    ) -> dict[str, Any]:
        row = CoverageContractRow(
            coverage_contract_id=coverage_contract_id,
            tenant_id=tenant_id,
            case_id=case_id,
            commitment_version_id=commitment_version_id,
            scope_id=scope_id,
            interval_start=interval_start,
            interval_end=interval_end,
            source_ids=list(source_ids),
            expected_record_classes=list(expected_record_classes),
            complete=complete,
            completeness_assertion=completeness_assertion,
            source_owner_attestation_id=source_owner_attestation_id,
            reviewer_approval_id=reviewer_approval_id,
            data_watermark=data_watermark,
            recorded_at=recorded_at,
            review_state=review_state,
            known_gaps=list(known_gaps),
            created_at=recorded_at,
        )
        with self._session_factory() as session, session.begin():
            session.add(row)
            try:
                session.flush()
            except IntegrityError as exc:
                raise CoverageContractConflictError(
                    "a coverage contract with this ID already exists in the case"
                ) from exc
        return self._to_dict(row)

    def get(
        self,
        *,
        tenant_id: str,
        case_id: str,
        coverage_contract_id: str,
    ) -> dict[str, Any]:
        with self._session_factory() as session:
            row = session.execute(
                select(CoverageContractRow).where(
                    CoverageContractRow.tenant_id == tenant_id,
                    CoverageContractRow.case_id == case_id,
                    CoverageContractRow.coverage_contract_id == coverage_contract_id,
                )
            ).scalar_one_or_none()
        if row is None:
            raise CoverageContractNotFoundError(
                f"no coverage contract {coverage_contract_id} in this case"
            )
        return self._to_dict(row)

    @staticmethod
    def _to_dict(row: CoverageContractRow) -> dict[str, Any]:
        return {
            "coverage_contract_id": row.coverage_contract_id,
            "tenant_id": row.tenant_id,
            "case_id": row.case_id,
            "commitment_version_id": row.commitment_version_id,
            "scope_id": row.scope_id,
            "interval_start": format_timestamp(row.interval_start),
            "interval_end": format_timestamp(row.interval_end),
            "source_ids": list(row.source_ids),
            "expected_record_classes": list(row.expected_record_classes),
            "complete": row.complete,
            "completeness_assertion": row.completeness_assertion,
            "source_owner_attestation_id": row.source_owner_attestation_id,
            "reviewer_approval_id": row.reviewer_approval_id,
            "data_watermark": format_timestamp(row.data_watermark) if row.data_watermark else None,
            "recorded_at": format_timestamp(row.recorded_at),
            "review_state": row.review_state,
            "known_gaps": list(row.known_gaps),
        }
