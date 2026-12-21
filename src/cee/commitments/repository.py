"""Persistence for server-bound commitment approval records."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..persistence.models import CommitmentApprovalRow
from ..schema import format_timestamp
from .errors import CommitmentApprovalConflictError, CommitmentApprovalNotFoundError

__all__ = [
    "CommitmentApprovalConflictError",
    "CommitmentApprovalNotFoundError",
    "CommitmentApprovalRepository",
]


class CommitmentApprovalRepository:
    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    def create(
        self,
        *,
        tenant_id: str,
        case_id: str,
        approval_id: str,
        commitment_id: str,
        version_id: str,
        reviewer_id: str,
        approved_at: datetime,
        commitment_sha256: str,
    ) -> dict[str, Any]:
        row = CommitmentApprovalRow(
            approval_id=approval_id,
            tenant_id=tenant_id,
            case_id=case_id,
            commitment_id=commitment_id,
            version_id=version_id,
            reviewer_id=reviewer_id,
            approved_at=approved_at,
            commitment_sha256=commitment_sha256,
            created_at=approved_at,
        )
        with self._session_factory() as session, session.begin():
            session.add(row)
            try:
                session.flush()
            except IntegrityError as exc:
                raise CommitmentApprovalConflictError(
                    "this commitment version is already approved"
                ) from exc
        return self._to_dict(row)

    def get(
        self,
        *,
        tenant_id: str,
        case_id: str,
        commitment_id: str,
        version_id: str,
    ) -> dict[str, Any]:
        with self._session_factory() as session:
            row = session.execute(
                select(CommitmentApprovalRow).where(
                    CommitmentApprovalRow.tenant_id == tenant_id,
                    CommitmentApprovalRow.case_id == case_id,
                    CommitmentApprovalRow.commitment_id == commitment_id,
                    CommitmentApprovalRow.version_id == version_id,
                )
            ).scalar_one_or_none()
        if row is None:
            raise CommitmentApprovalNotFoundError(
                f"no approval record for commitment {commitment_id} version {version_id}"
            )
        return self._to_dict(row)

    @staticmethod
    def _to_dict(row: CommitmentApprovalRow) -> dict[str, Any]:
        return {
            "approval_id": row.approval_id,
            "tenant_id": row.tenant_id,
            "case_id": row.case_id,
            "commitment_id": row.commitment_id,
            "version_id": row.version_id,
            "reviewer_id": row.reviewer_id,
            "approved_at": format_timestamp(row.approved_at),
            "commitment_sha256": row.commitment_sha256,
            "created_at": format_timestamp(row.created_at),
        }
