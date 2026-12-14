from __future__ import annotations

import unittest
from types import SimpleNamespace

from cee.profiles.export import (
    EXPORT_FORMAT,
    RunExportIntegrityError,
    build_export_bundle,
    render_run_report,
    verify_export_bundle,
)
from cee.schema import sha256_hex


def _sealed_result() -> dict:
    result_payload = {
        "schema_version": "assessment/0.1",
        "primary_status": "PARTIALLY_FULFILLED",
        "dimensions": {
            "commitment_state": "valid",
            "execution_state": "partial",
            "blocker_attribution": "none",
            "timing_state": "within_window",
        },
        "coverage": {
            "state": "unknown",
            "contract_id": None,
            "limits": ["No EvidenceCoverageContract was supplied."],
        },
        "reason_codes": ["EXECUTION_PARTIAL"],
        "missing": ["blocker evidence missing"],
        "conflicts": ["quantity evidence is partial"],
        "execution_quantity": 420,
        "target_quantity": 500,
    }
    envelope = {
        "schema_version": "cee.assessment-envelope/0.1",
        "assessment_id": "assessment-1",
        "profile_id": "commitment.quantity_threshold",
        "profile_version": "0.1",
        "run_status": "completed",
        "as_of": "2026-12-14T00:00:00Z",
        "input_sha256": "a" * 64,
        "result_payload": result_payload,
        "evidence_ids": ["evidence-1"],
        "warnings": ["quantity evidence is partial"],
        "limitations": ["This result is not a universal legal judgment."],
    }
    envelope["output_sha256"] = sha256_hex(envelope)
    return envelope


def _rows():
    profile_input = {
        "commitment": {
            "commitment_id": "commitment-1",
            "version_id": "commitment-version-1",
            "statement_text": "Deliver 500 boxes.",
            "approval_id": "approval-1",
            "reviewer_id": "reviewer-1",
            "source_evidence_id": "evidence-0",
            "source_locator": {"json_path": "$.statement"},
        },
        "evidence": [
            {
                "evidence_id": "evidence-1",
                "source_id": "source-1",
                "media_type": "application/json",
                "locator": {"json_path": "$.quantity"},
                "review_state": "admitted",
                "decision_id": "decision-1",
            }
        ],
        "normalizations": [
            {
                "normalization_id": "normalization-1",
                "evidence_id": "evidence-1",
                "value_path": "delivery.quantity",
                "normalizer_id": "cee.quantity",
                "normalizer_version": "1.0.0",
                "output_sha256": "b" * 64,
                "source_locator": {"json_path": "$.quantity"},
            }
        ],
        "signals": [],
        "as_of": "2026-12-14T00:00:00Z",
    }
    manifest = {
        "run_id": "run-1",
        "case_id": "case-1",
        "profile_id": "commitment.quantity_threshold",
        "profile_version": "0.1",
        "ruleset_version": "judge/0.1",
        "as_of": "2026-12-14T00:00:00Z",
        "software_commit_sha": "0123456789abcdef0123456789abcdef01234567",
        "created_at": "2026-12-14T00:00:01Z",
        "inputs": [],
        "evidence_refs": [],
        "profile_input_sha256": sha256_hex(profile_input),
    }
    manifest["manifest_sha256"] = sha256_hex(manifest)
    result = _sealed_result()
    return (
        SimpleNamespace(
            payload_json={"manifest": manifest, "profile_input": profile_input},
            manifest_sha256=manifest["manifest_sha256"],
        ),
        SimpleNamespace(
            output_json=result,
            output_sha256=result["output_sha256"],
            result_id="result-1",
        ),
        manifest,
        profile_input,
        result,
    )


class ProfileExportTests(unittest.TestCase):
    def test_export_contains_verifiable_manifest_input_and_result(self):
        manifest_row, result_row, manifest, _, result = _rows()
        bundle = build_export_bundle(manifest_row, result_row)

        self.assertEqual(bundle["format"], EXPORT_FORMAT)
        self.assertEqual(bundle["run_id"], "run-1")
        self.assertEqual(bundle["profile_id"], "commitment.quantity_threshold")
        self.assertEqual(bundle["profile_version"], "0.1")
        self.assertEqual(bundle["ruleset_version"], "judge/0.1")
        self.assertEqual(bundle["source"]["manifest_sha256"], manifest["manifest_sha256"])
        self.assertEqual(bundle["source"]["output_sha256"], result["output_sha256"])
        self.assertEqual(bundle["package"]["result"], result)
        self.assertEqual(
            bundle["package_sha256"],
            sha256_hex(bundle["package"]),
        )

        ok, errors = verify_export_bundle(bundle)
        self.assertTrue(ok, errors)

    def test_export_tampering_is_detected(self):
        manifest_row, result_row, _, _, _ = _rows()
        bundle = build_export_bundle(manifest_row, result_row)
        bundle["package"]["result"]["result_payload"]["primary_status"] = "FULFILLED"

        ok, errors = verify_export_bundle(bundle)
        self.assertFalse(ok)
        self.assertTrue(any("output_sha256" in item for item in errors))
        self.assertTrue(any("package_sha256" in item for item in errors))

    def test_export_rejects_inconsistent_stored_manifest(self):
        manifest_row, result_row, manifest, _, _ = _rows()
        manifest_row.manifest_sha256 = "0" * 64
        with self.assertRaises(RunExportIntegrityError):
            build_export_bundle(manifest_row, result_row)

    def test_human_report_contains_result_evidence_review_and_caveats(self):
        manifest_row, result_row, manifest, profile_input, result = _rows()
        report = render_run_report(manifest, profile_input, result)

        self.assertIn("PARTIALLY_FULFILLED", report)
        self.assertIn("EXECUTION_PARTIAL", report)
        self.assertIn("evidence-1", report)
        self.assertIn("$.quantity", report)
        self.assertIn("decision-1", report)
        self.assertIn("limitation", report.lower())
        self.assertIn("No EvidenceCoverageContract was supplied.", report)


if __name__ == "__main__":
    unittest.main()
