"""Unit tests for the server-bound commitment approval verifier."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from cee.commitments.approval import CommitmentApprovalError, CommitmentApprovalService
from cee.commitments.errors import CommitmentApprovalNotFoundError
from cee.schema import FrozenCommitment, QuantityThreshold, format_timestamp, seal_commitment


class _StubRepository:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def get(self, **kwargs):
        if self.error is not None:
            raise self.error
        return self.result

    def create(self, **kwargs):
        return kwargs


def _commitment(reviewer_id="usr-approver", approval_id="c0-approval-1"):
    now = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)
    return seal_commitment(FrozenCommitment(
        commitment_id="commitment-1",
        version_id="version-1",
        speaker_id="speaker",
        obligor_id="obligor",
        statement_text="Deliver 500 boxes",
        source_evidence_id="ev-1",
        source_artifact_sha256="a" * 64,
        source_locator={"kind": "json_value", "json_path": "$.statement"},
        criterion=QuantityThreshold(
            target_quantity=500,
            unit_code="boxes",
            scope_id="site-aden",
            interval_start=datetime(2026, 12, 1, tzinfo=timezone.utc),
            interval_end=datetime(2027, 1, 1, tzinfo=timezone.utc),
        ),
        due_at=None,
        reviewer_id=reviewer_id,
        approval_id=approval_id,
        approved_at=now,
        recorded_at=now,
    ))


class CommitmentApprovalVerifyTests(unittest.TestCase):
    def test_verify_rejects_missing_approval_record(self):
        service = CommitmentApprovalService(
            repository=_StubRepository(error=CommitmentApprovalNotFoundError("missing"))
        )
        with self.assertRaises(CommitmentApprovalError):
            service.verify(tenant_id="t", case_id="c", commitment=_commitment())

    def test_verify_accepts_matching_approval(self):
        commitment = _commitment()
        approval = {
            "reviewer_id": "usr-approver",
            "approval_id": "c0-approval-1",
            "commitment_sha256": commitment.content_sha256,
            "approved_at": format_timestamp(commitment.approved_at),
        }
        service = CommitmentApprovalService(repository=_StubRepository(result=approval))
        self.assertEqual(
            service.verify(tenant_id="t", case_id="c", commitment=commitment),
            approval,
        )

    def test_verify_rejects_tampered_approver_identity(self):
        commitment = _commitment(reviewer_id="usr-approver", approval_id="c0-approval-1")
        approval = {
            "reviewer_id": "usr-someone-else",
            "approval_id": "c0-approval-1",
            "commitment_sha256": commitment.content_sha256,
            "approved_at": format_timestamp(commitment.approved_at),
        }
        service = CommitmentApprovalService(repository=_StubRepository(result=approval))
        with self.assertRaises(CommitmentApprovalError):
            service.verify(tenant_id="t", case_id="c", commitment=commitment)

    def test_verify_rejects_digest_mismatch(self):
        commitment = _commitment()
        approval = {
            "reviewer_id": "usr-approver",
            "approval_id": "c0-approval-1",
            "commitment_sha256": "b" * 64,
            "approved_at": format_timestamp(commitment.approved_at),
        }
        service = CommitmentApprovalService(repository=_StubRepository(result=approval))
        with self.assertRaises(CommitmentApprovalError):
            service.verify(tenant_id="t", case_id="c", commitment=commitment)


if __name__ == "__main__":
    unittest.main()
