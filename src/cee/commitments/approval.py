"""Server-bound commitment approval: the approver identity is injected and recorded here."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from ..schema import (
    FrozenCommitment,
    QuantityThreshold,
    canonical_bytes,
    format_timestamp,
    parse_timestamp,
    seal_commitment,
    validate_commitment,
)
from .errors import CommitmentApprovalConflictError, CommitmentApprovalNotFoundError


class CommitmentApprovalError(ValueError):
    """The commitment cannot be approved or verified by the authenticated path."""


class CommitmentApprovalService:
    """Create and verify immutable approval records bound to the authenticated actor."""

    def __init__(
        self,
        *,
        repository: Any,
        activity_repository: Any | None = None,
    ) -> None:
        self.repository = repository
        self.activity_repository = activity_repository

    def approve(
        self,
        *,
        tenant_id: str,
        case_id: str,
        actor_id: str,
        draft: dict[str, Any],
    ) -> dict[str, Any]:
        if not isinstance(draft, dict):
            raise CommitmentApprovalError("commitment draft must be a JSON object")
        now = datetime.now(timezone.utc)
        approval_id = "c0-approval-" + uuid4().hex
        payload = dict(draft)
        # The server is the authority for approval identity and timing; any
        # client-supplied approval fields are discarded and replaced here.
        payload["reviewer_id"] = actor_id
        payload["approval_id"] = approval_id
        payload["approved_at"] = format_timestamp(now)
        payload["recorded_at"] = format_timestamp(now)
        payload["approved"] = True
        payload.pop("content_sha256", None)
        criterion_payload = payload.pop("criterion", None)
        if not isinstance(criterion_payload, dict):
            raise CommitmentApprovalError("commitment.criterion is required")
        try:
            payload["criterion"] = QuantityThreshold(**criterion_payload)
            commitment = FrozenCommitment(**payload)
        except (TypeError, ValueError) as exc:
            raise CommitmentApprovalError(str(exc)) from exc
        commitment = seal_commitment(commitment)
        try:
            validate_commitment(commitment)
        except ValueError as exc:
            raise CommitmentApprovalError(str(exc)) from exc

        approval = self.repository.create(
            tenant_id=tenant_id,
            case_id=case_id,
            approval_id=approval_id,
            commitment_id=commitment.commitment_id,
            version_id=commitment.version_id,
            reviewer_id=actor_id,
            approved_at=commitment.approved_at,
            commitment_sha256=commitment.content_sha256,
        )
        if self.activity_repository is not None:
            self.activity_repository.record(
                tenant_id=tenant_id,
                case_id=case_id,
                actor_id=actor_id,
                operation="commitment.approved",
                target_type="commitment",
                target_id=commitment.commitment_id,
                reference=approval_id,
                method=None,
                route=None,
                status_code=None,
                occurred_at=commitment.approved_at,
            )
        return {
            "commitment": json.loads(canonical_bytes(commitment.to_dict()).decode("utf-8")),
            "approval": approval,
        }

    def get_approval(
        self,
        *,
        tenant_id: str,
        case_id: str,
        commitment_id: str,
        version_id: str,
    ) -> dict[str, Any]:
        return self.repository.get(
            tenant_id=tenant_id,
            case_id=case_id,
            commitment_id=commitment_id,
            version_id=version_id,
        )

    def verify(
        self,
        *,
        tenant_id: str,
        case_id: str,
        commitment: FrozenCommitment,
    ) -> dict[str, Any]:
        """Assert the sealed commitment matches its recorded, authenticated approval."""
        if commitment.content_sha256 is None:
            raise CommitmentApprovalError("commitment is not sealed")
        try:
            approval = self.repository.get(
                tenant_id=tenant_id,
                case_id=case_id,
                commitment_id=commitment.commitment_id,
                version_id=commitment.version_id,
            )
        except CommitmentApprovalNotFoundError as exc:
            raise CommitmentApprovalError(
                "commitment has no recorded approval in this case"
            ) from exc
        if (
            approval["reviewer_id"] != commitment.reviewer_id
            or approval["approval_id"] != commitment.approval_id
            or approval["commitment_sha256"] != commitment.content_sha256
            or parse_timestamp(approval["approved_at"], "approval.approved_at")
            != commitment.approved_at
        ):
            raise CommitmentApprovalError(
                "commitment approval identity or digest does not match the recorded approval"
            )
        return approval
