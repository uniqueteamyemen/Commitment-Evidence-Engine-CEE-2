"""Unit tests for the server-bound evidence coverage contract service."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from cee.coverage.errors import CoverageContractNotFoundError
from cee.coverage.service import CoverageContractError, CoverageService
from cee.schema import EvidenceCoverageContract, format_timestamp


class _StubRepository:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.created = None

    def create(self, **kwargs):
        if self.error is not None:
            raise self.error
        self.created = kwargs
        return kwargs

    def get(self, **kwargs):
        if self.error is not None:
            raise self.error
        return self.result


def _draft():
    return {
        "commitment_version_id": "commitment-version-1",
        "scope_id": "site-aden",
        "interval_start": "2026-12-01T00:00:00+00:00",
        "interval_end": "2027-01-01T00:00:00+00:00",
        "source_ids": ["ev-1", "ev-2"],
        "expected_record_classes": ["execution_progressed"],
        "complete": False,
        "completeness_assertion": "Coverage declared over the committed interval.",
        "known_gaps": [],
    }


class CoverageServiceRecordTests(unittest.TestCase):
    def test_record_injects_authenticated_reviewer_and_admitted_state(self):
        repo = _StubRepository()
        service = CoverageService(repository=repo)
        result = service.record(tenant_id="t", case_id="c", actor_id="usr-1", draft=_draft())
        self.assertEqual(result["coverage_contract"]["reviewer_approval_id"], "usr-1")
        self.assertEqual(result["coverage_contract"]["review_state"], "admitted")
        self.assertTrue(result["coverage_contract"]["coverage_contract_id"].startswith("cov-"))
        self.assertEqual(repo.created["reviewer_approval_id"], "usr-1")

    def test_record_rejects_complete_without_required_fields(self):
        draft = _draft()
        draft["complete"] = True
        service = CoverageService(repository=_StubRepository())
        with self.assertRaises(CoverageContractError):
            service.record(tenant_id="t", case_id="c", actor_id="usr-1", draft=draft)

    def test_record_rejects_missing_criterion_fields(self):
        draft = _draft()
        del draft["scope_id"]
        service = CoverageService(repository=_StubRepository())
        with self.assertRaises(CoverageContractError):
            service.record(tenant_id="t", case_id="c", actor_id="usr-1", draft=draft)


class CoverageServiceResolveTests(unittest.TestCase):
    def test_resolve_reconstructs_contract_without_tenant_case(self):
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        row = {
            "tenant_id": "t",
            "case_id": "c",
            "coverage_contract_id": "cov-1",
            "commitment_version_id": "commitment-version-1",
            "scope_id": "site-aden",
            "interval_start": format_timestamp(now),
            "interval_end": format_timestamp(datetime(2027, 1, 1, tzinfo=timezone.utc)),
            "source_ids": ["ev-1"],
            "expected_record_classes": ["execution_progressed"],
            "complete": False,
            "completeness_assertion": "Coverage declared.",
            "source_owner_attestation_id": None,
            "reviewer_approval_id": "usr-1",
            "data_watermark": None,
            "recorded_at": format_timestamp(now),
            "review_state": "admitted",
            "known_gaps": [],
        }
        service = CoverageService(repository=_StubRepository(result=row))
        contract = service.resolve(tenant_id="t", case_id="c", coverage_contract_id="cov-1")
        self.assertIsInstance(contract, EvidenceCoverageContract)
        self.assertEqual(contract.coverage_contract_id, "cov-1")
        self.assertEqual(contract.commitment_version_id, "commitment-version-1")

    def test_resolve_propagates_not_found(self):
        service = CoverageService(
            repository=_StubRepository(error=CoverageContractNotFoundError("missing"))
        )
        with self.assertRaises(CoverageContractNotFoundError):
            service.resolve(tenant_id="t", case_id="c", coverage_contract_id="cov-1")


if __name__ == "__main__":
    unittest.main()
