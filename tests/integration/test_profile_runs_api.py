from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient

from cee.api import RequestContext, create_app
from cee.jobs.worker import JobHandlerRegistry, JobWorker
from cee.profiles.export import verify_export_bundle
from cee.runtime.contracts import JobStage
from cee.persistence.database import build_engine, build_session_factory
from cee.persistence.models import RunManifestRow, AssessmentResultRow, TenantRow
from cee.identity import AuthService
from cee.storage import LocalFilesystemArtifactStorage
from sqlalchemy import select


DATABASE_URL = os.environ.get("CEE_DATABASE_URL")
UTC = timezone.utc


class ScopedJobRepository:
    def __init__(self, repository, tenant_id, case_id):
        self.repository = repository
        self.tenant_id = tenant_id
        self.case_id = case_id

    def claim_next(self, *, worker_id, lease_seconds=60):
        return self.repository.claim_next(
            worker_id=worker_id,
            lease_seconds=lease_seconds,
            tenant_id=self.tenant_id,
            case_id=self.case_id,
        )

    def __getattr__(self, name):
        return getattr(self.repository, name)


@unittest.skipUnless(DATABASE_URL, "CEE_DATABASE_URL is required for profile-run integration tests")
class CommitmentProfileRunIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = build_engine(DATABASE_URL)
        cls.session_factory = build_session_factory(cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        self.tenant_id = f"tenant-{uuid4().hex}"
        self.actor_id = f"profile-run-test-{uuid4().hex}"
        with self.session_factory() as session, session.begin():
            session.add(TenantRow(
                tenant_id=self.tenant_id,
                name="CEE profile run integration tenant",
                created_at=datetime.now(UTC),
            ))
        self.temp_root = tempfile.TemporaryDirectory(prefix="cee-profile-run-")
        self.storage = LocalFilesystemArtifactStorage(self.temp_root.name)
        self.app = create_app(
            session_factory=self.session_factory,
            storage=self.storage,
            context_provider=lambda: RequestContext(
                tenant_id=self.tenant_id,
                actor_id=self.actor_id,
            ),
            software_commit_sha="0123456789abcdef0123456789abcdef01234567",
        )
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.temp_root.cleanup()

    def create_case(self):
        response = self.client.post("/cases", json={
            "title": "Commitment profile execution",
            "profile_id": "commitment.quantity_threshold",
            "profile_version": "0.1",
        })
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["case_id"]

    def upload_json(self, case_id, filename, value):
        import json
        data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        response = self.client.post(
            f"/cases/{case_id}/inputs",
            files={"file": (filename, data, "application/json")},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def run_extraction_worker(self, case_id):
        handlers = JobHandlerRegistry()
        handlers.register(JobStage.EXTRACTION, self.app.state.extraction_service.handle_job)
        worker = JobWorker(
            ScopedJobRepository(self.app.state.job_repository, self.tenant_id, case_id),
            handlers,
            worker_id=f"profile-worker-{uuid4().hex[:8]}",
            lease_seconds=30,
            retry_delay_seconds=0,
            heartbeat_interval_seconds=5,
        )
        self.assertTrue(worker.run_once())

    def extract(self, case_id, input_id):
        queued = self.client.post(
            f"/cases/{case_id}/inputs/{input_id}/extractions",
            json={},
        )
        self.assertEqual(queued.status_code, 202, queued.text)
        for _ in range(queued.json()["job_count"]):
            self.run_extraction_worker(case_id)
        response = self.client.get(
            f"/cases/{case_id}/inputs/{input_id}/extractions"
        )
        self.assertEqual(response.status_code, 200, response.text)
        extraction = response.json()["results"][0]
        segments = self.client.get(
            f"/cases/{case_id}/inputs/{input_id}/extractions/"
            f"{extraction['extraction_id']}/segments"
        )
        self.assertEqual(segments.status_code, 200, segments.text)
        return extraction, segments.json()["segments"]

    def register_and_accept(self, case_id, input_id, extraction, segment, reason):
        registered = self.client.post(f"/cases/{case_id}/evidence", json={
            "input_id": input_id,
            "extraction_id": extraction["extraction_id"],
            "segment_id": segment["segment_id"],
        })
        self.assertEqual(registered.status_code, 201, registered.text)
        evidence_id = registered.json()["evidence_id"]
        reviewed = self.client.post(
            f"/cases/{case_id}/evidence/{evidence_id}/review",
            json={"action": "accept", "reason": reason},
        )
        self.assertEqual(reviewed.status_code, 201, reviewed.text)
        current = self.client.get(f"/cases/{case_id}/evidence/{evidence_id}")
        self.assertEqual(current.status_code, 200, current.text)
        self.assertEqual(current.json()["review_state"], "accepted")
        return current.json()

    def test_verified_event_normalization_runs_commitment_profile_and_persists_result(self):
        case_id = self.create_case()

        c0_input = self.upload_json(case_id, "commitment.json", {
            "statement": "Deliver 500 boxes to the Aden site during December 2026.",
            "source_reference": "contract-page-1",
        })
        c0_extraction, c0_segments = self.extract(case_id, c0_input["input_id"])
        c0_statement = "Deliver 500 boxes to the Aden site during December 2026."
        c0_segment = next(
            item for item in c0_segments
            if item["kind"] == "json_value"
            and item["locator"]["json_path"] == '$["statement"]'
            and item["value"] == c0_statement
        )
        c0_evidence = self.register_and_accept(
            case_id,
            c0_input["input_id"],
            c0_extraction,
            c0_segment,
            "The captured source contains the stated quantity, unit, and delivery scope.",
        )

        event_time = datetime.now(UTC) - timedelta(hours=1)
        event_input = self.upload_json(case_id, "delivery-event.json", {
            "event_type": "execution_progressed",
            "occurred_at": event_time.isoformat(),
            "attributes": {
                "execution_event_key": "shipment-aden-001",
                "quantity": 420,
                "unit_code": "boxes",
                "scope_id": "site-aden",
            },
        })
        event_extraction, event_segments = self.extract(case_id, event_input["input_id"])
        event_segment = next(
            item for item in event_segments
            if item["kind"] == "json_object" and item["locator"]["json_path"] == "$"
        )
        event_evidence = self.register_and_accept(
            case_id,
            event_input["input_id"],
            event_extraction,
            event_segment,
            "The extracted record states that 420 boxes were delivered to the Aden site.",
        )

        normalized = self.client.post(
            f"/cases/{case_id}/evidence/{event_evidence['evidence_id']}/normalizations",
            json={"value_path": "delivery.event", "value_type": "event"},
        )
        self.assertEqual(normalized.status_code, 201, normalized.text)
        normalization = normalized.json()["normalization"]
        self.assertEqual(normalization["normalizer_id"], "cee.event")
        self.assertEqual(
            normalization["normalized_value"]["attributes"]["quantity"],
            420,
        )

        c0_draft = {
            "commitment_id": f"commitment-{uuid4().hex}",
            "version_id": f"commitment-version-{uuid4().hex}",
            "speaker_id": "authorized-speaker",
            "obligor_id": "delivery-operator",
            "statement_text": c0_statement,
            "source_evidence_id": c0_evidence["evidence_id"],
            "source_artifact_sha256": c0_evidence["provenance"]["source"]["artifact_sha256"],
            "source_locator": c0_evidence["locator"],
            "criterion": {
                "target_quantity": 500,
                "unit_code": "boxes",
                "scope_id": "site-aden",
                "interval_start": "2026-12-01T00:00:00+00:00",
                "interval_end": "2027-01-01T00:00:00+00:00",
            },
            "due_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
            "authenticity": "verified",
        }
        approved = self.client.post(
            f"/cases/{case_id}/commitment-approvals",
            json={"commitment": c0_draft},
        )
        self.assertEqual(approved.status_code, 201, approved.text)
        self.assertEqual(approved.json()["approval"]["reviewer_id"], self.actor_id)
        c0_payload = approved.json()["commitment"]
        self.assertTrue(c0_payload.get("content_sha256"))

        coverage = self.client.post(
            f"/cases/{case_id}/coverage-contracts",
            json={
                "commitment_version_id": c0_payload["version_id"],
                "scope_id": "site-aden",
                "interval_start": "2026-12-01T00:00:00+00:00",
                "interval_end": "2027-01-01T00:00:00+00:00",
                "source_ids": [c0_evidence["evidence_id"], event_evidence["evidence_id"]],
                "expected_record_classes": ["execution_progressed"],
                "complete": False,
                "completeness_assertion": "Coverage declared over the committed interval.",
                "known_gaps": [],
            },
        )
        self.assertEqual(coverage.status_code, 201, coverage.text)
        coverage_contract = coverage.json()["coverage_contract"]
        coverage_contract_id = coverage_contract["coverage_contract_id"]
        self.assertEqual(coverage_contract["reviewer_approval_id"], self.actor_id)

        run_as_of = datetime.now(UTC) + timedelta(seconds=5)
        response = self.client.post(
            f"/cases/{case_id}/runs",
            json={
                "as_of": run_as_of.isoformat(),
                "commitment": c0_payload,
                "normalization_ids": [normalization["normalization_id"]],
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        created = response.json()
        self.assertEqual(created["manifest"]["profile_id"], "commitment.quantity_threshold")
        self.assertEqual(created["manifest"]["profile_version"], "0.1")
        self.assertEqual(len(created["manifest"]["evidence_refs"]), 2)

        # The registry lists all domain profiles but grants production execution
        # only to implemented profile versions with a registered handler.
        catalogue = self.client.get("/profiles")
        self.assertEqual(catalogue.status_code, 200, catalogue.text)
        catalogue_by_id = {item["profile_id"]: item for item in catalogue.json()["profiles"]}
        self.assertTrue(catalogue_by_id["commitment.quantity_threshold"]["production_runner_available"])
        self.assertTrue(catalogue_by_id["research.claim_source_review"]["production_runner_available"])
        self.assertFalse(catalogue_by_id["historical.juncture_attention"]["production_runner_available"])

        generic = self.client.post(
            f"/cases/{case_id}/profile-runs",
            json={
                "profile_id": "commitment.quantity_threshold",
                "profile_version": "0.1",
                "as_of": run_as_of.isoformat(),
                "input": {
                    "commitment": c0_payload,
                    "normalization_ids": [normalization["normalization_id"]],
                    "input_ids": [c0_input["input_id"], event_input["input_id"]],
                    "coverage_contract_id": coverage_contract_id,
                },
            },
        )
        self.assertEqual(generic.status_code, 201, generic.text)
        generic_run = generic.json()
        self.assertEqual(generic_run["manifest"]["profile_id"], "commitment.quantity_threshold")
        generic_coverage = generic_run["result"]["result_payload"]["coverage"]
        self.assertEqual(generic_coverage["contract_id"], coverage_contract_id)
        self.assertEqual(generic_coverage["state"], "incomplete")
        self.assertIn("COVERAGE_WATERMARK_INCOMPLETE", generic_coverage["limits"])
        self.assertEqual(
            {item["input_id"] for item in generic_run["manifest"]["inputs"]},
            {c0_input["input_id"], event_input["input_id"]},
        )
        generic_export = self.client.get(
            f"/cases/{case_id}/runs/{generic_run['run_id']}/export"
        )
        self.assertEqual(generic_export.status_code, 200, generic_export.text)
        generic_snapshots = generic_export.json()["package"]["profile_input"]["input_snapshots"]
        self.assertEqual(
            {item["input_id"] for item in generic_snapshots},
            {c0_input["input_id"], event_input["input_id"]},
        )
        for item in generic_snapshots:
            self.assertTrue(item["source_observations"], item)
            outcomes = {observation["outcome"] for observation in item["source_observations"]}
            expected_state = next(iter(outcomes)) if len(outcomes) == 1 else "multiple_observations"
            self.assertEqual(item["source_state"], expected_state, item)
        normalized_ref = next(
            item for item in created["manifest"]["evidence_refs"]
            if item["evidence_id"] == event_evidence["evidence_id"]
        )
        self.assertEqual(
            normalized_ref["normalization_ids"],
            [normalization["normalization_id"]],
        )

        result = created["result"]["result_payload"]
        self.assertEqual(result["execution_quantity"], 420)
        self.assertEqual(result["dimensions"]["execution_state"], "partial")
        self.assertEqual(result["primary_status"], "PARTIALLY_FULFILLED")
        self.assertEqual(len(result["signal_ids_used"]), 1)
        self.assertTrue(result["signal_ids_used"][0].startswith("sig-"))

        listed = self.client.get(f"/cases/{case_id}/runs")
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual(listed.json()["total"], 2)
        detail = self.client.get(
            f"/cases/{case_id}/runs/{created['run_id']}"
        )
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(
            detail.json()["manifest_sha256"],
            created["manifest"]["manifest_sha256"],
        )
        self.assertEqual(
            detail.json()["output_sha256"],
            created["result"]["output_sha256"],
        )

        exported = self.client.get(
            f"/cases/{case_id}/runs/{created['run_id']}/export"
        )
        self.assertEqual(exported.status_code, 200, exported.text)
        bundle = exported.json()
        self.assertEqual(bundle["format"], "cee.profile-run-export/1.0")
        self.assertEqual(bundle["run_id"], created["run_id"])
        self.assertEqual(bundle["package"]["manifest"], created["manifest"])
        self.assertEqual(
            bundle["package"]["result"]["output_sha256"],
            created["result"]["output_sha256"],
        )
        export_ok, export_errors = verify_export_bundle(bundle)
        self.assertTrue(export_ok, export_errors)
        report = bundle["report_markdown"]
        self.assertIn("PARTIALLY_FULFILLED", report)
        self.assertIn("Inputs and source observations", report)
        self.assertIn("acquired", report)
        self.assertIn(event_evidence["evidence_id"], report)
        self.assertIn(normalization["normalization_id"], report)
        for evidence_ref in created["manifest"]["evidence_refs"]:
            if evidence_ref["review_decision_id"]:
                self.assertIn(evidence_ref["review_decision_id"], report)

        replayed = self.client.post(
            f"/cases/{case_id}/runs/{created['run_id']}/replay"
        )
        self.assertEqual(replayed.status_code, 200, replayed.text)
        replay = replayed.json()
        self.assertTrue(replay["comparison"]["identical"], replay["comparison"])
        self.assertEqual(
            replay["replayed_output_sha256"],
            created["result"]["output_sha256"],
        )

        with self.session_factory() as session:
            manifest_row = session.execute(
                select(RunManifestRow).where(
                    RunManifestRow.tenant_id == self.tenant_id,
                    RunManifestRow.case_id == case_id,
                    RunManifestRow.run_id == created["run_id"],
                )
            ).scalar_one()
            result_row = session.execute(
                select(AssessmentResultRow).where(
                    AssessmentResultRow.tenant_id == self.tenant_id,
                    AssessmentResultRow.case_id == case_id,
                    AssessmentResultRow.run_id == created["run_id"],
                )
            ).scalar_one()
        self.assertEqual(manifest_row.manifest_sha256, created["manifest"]["manifest_sha256"])
        self.assertEqual(result_row.output_sha256, created["result"]["output_sha256"])

    def test_profile_run_cannot_read_another_tenants_case(self):
        response = self.client.post("/cases", json={
            "title": "Private commitment profile",
            "profile_id": "commitment.quantity_threshold",
            "profile_version": "0.1",
        })
        self.assertEqual(response.status_code, 201)
        case_id = response.json()["case_id"]

        from cee.api import RequestContext
        foreign_app = create_app(
            session_factory=self.session_factory,
            storage=self.storage,
            context_provider=lambda: RequestContext(
                tenant_id=f"tenant-{uuid4().hex}",
                actor_id="foreign-runner",
            ),
            software_commit_sha="0123456789abcdef0123456789abcdef01234567",
        )
        foreign_client = TestClient(foreign_app)
        try:
            response = foreign_client.get(f"/cases/{case_id}/runs")
            self.assertEqual(response.status_code, 404)
        finally:
            foreign_client.close()

    def test_research_profile_runs_from_accepted_evidence_replays_and_exports(self):
        from cee.profiles.export import verify_export_bundle

        created_case = self.client.post("/cases", json={
            "title": "Evidence-bound research lexical review",
            "profile_id": "research.claim_source_review",
            "profile_version": "0.1",
        })
        self.assertEqual(created_case.status_code, 201, created_case.text)
        case_id = created_case.json()["case_id"]

        claim_text = "Study reported 420 participants in the cohort."
        source_text = (
            "Study reported 420 participants in the cohort and included three hospitals."
        )
        from cee.profiles.frozen_understanding import seal_understanding_artifact

        def _understanding_rep(**overrides):
            base = {field: {"values": []} for field in (
                "entity", "relation_direction", "quantity_unit", "time",
                "negation", "exception", "scope", "causality",
            )}
            base.update(overrides)
            return base

        understanding = {
            "claim": seal_understanding_artifact(
                kind="claim", model="deepseek-flash", provider_model_label="deepseek-flash",
                model_version="unavailable", instructions="claim phase (test)",
                created_at="2026-12-24T17:00:00Z",
                input_sha256=hashlib.sha256(claim_text.encode("utf-8")).hexdigest(),
                representation=_understanding_rep(entity={"values": ["Study reported", "cohort participants"]}),
            ),
            "source": seal_understanding_artifact(
                kind="source", model="deepseek-flash", provider_model_label="deepseek-flash",
                model_version="unavailable", instructions="source phase (test)",
                created_at="2026-12-24T17:01:00Z",
                input_sha256=hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
                representation=_understanding_rep(entity={"values": ["Study reported", "cohort"]}),
            ),
        }
        claim_input = self.upload_json(case_id, "claim.json", {"claim": claim_text})
        claim_extraction, claim_segments = self.extract(case_id, claim_input["input_id"])
        claim_segment = next(
            item for item in claim_segments
            if item["kind"] == "json_value" and item["locator"]["json_path"] == '$["claim"]'
        )
        registered = self.client.post(f"/cases/{case_id}/evidence", json={
            "input_id": claim_input["input_id"],
            "extraction_id": claim_extraction["extraction_id"],
            "segment_id": claim_segment["segment_id"],
        })
        self.assertEqual(registered.status_code, 201, registered.text)
        claim_evidence_id = registered.json()["evidence_id"]

        source_input = self.upload_json(case_id, "source.json", {"source": source_text})
        source_extraction, source_segments = self.extract(case_id, source_input["input_id"])
        source_segment = next(
            item for item in source_segments
            if item["kind"] == "json_value" and item["locator"]["json_path"] == '$["source"]'
        )
        source_evidence = self.register_and_accept(
            case_id,
            source_input["input_id"],
            source_extraction,
            source_segment,
            "The source states the sentence used for lexical comparison.",
        )

        run_as_of = datetime.now(UTC) + timedelta(minutes=1)
        request_body = {
            "profile_id": "research.claim_source_review",
            "profile_version": "0.1",
            "as_of": run_as_of.isoformat(),
            "input": {
                "claim_evidence_id": claim_evidence_id,
                "source_evidence_id": source_evidence["evidence_id"],
                "understanding": understanding,
            },
        }
        pending = self.client.post(f"/cases/{case_id}/profile-runs", json=request_body)
        self.assertEqual(pending.status_code, 422, pending.text)

        accepted_claim = self.client.post(
            f"/cases/{case_id}/evidence/{claim_evidence_id}/review",
            json={
                "action": "accept",
                "reason": "The captured claim text is the accepted research claim.",
            },
        )
        self.assertEqual(accepted_claim.status_code, 201, accepted_claim.text)

        with_client_text = {
            **request_body,
            "input": {
                **request_body["input"],
                "source_text": "Client supplied source text must never be trusted.",
            },
        }
        rejected = self.client.post(
            f"/cases/{case_id}/profile-runs", json=with_client_text
        )
        self.assertEqual(rejected.status_code, 422, rejected.text)

        response = self.client.post(f"/cases/{case_id}/profile-runs", json=request_body)
        self.assertEqual(response.status_code, 201, response.text)
        created = response.json()
        self.assertEqual(created["manifest"]["profile_id"], "research.claim_source_review")
        self.assertEqual(created["manifest"]["ruleset_version"], "research-lexical/0.2")
        self.assertEqual(len(created["manifest"]["evidence_refs"]), 2)
        result_payload = created["result"]["result_payload"]
        self.assertEqual(result_payload["claim_id"], claim_evidence_id)
        self.assertEqual(result_payload["source_id"], source_evidence["evidence_id"])
        self.assertEqual(result_payload["source_outcome"], "source_valid")
        self.assertEqual(result_payload["lexical_coverage_permille"], 1000)
        self.assertEqual(result_payload["match_status"], "lexically_aligned")
        self.assertEqual(
            result_payload["assessment_boundary"],
            "lexical_alignment_only_not_entailment",
        )
        # Sentence-scoped negation fields must be part of the persisted official
        # run output (not a separate script).
        self.assertIn("negation_pairs", result_payload)
        self.assertIn("negation_agrees", result_payload)
        self.assertIn("negation_unresolved_sentences", result_payload)
        self.assertIs(result_payload["negation_agrees"], True)
        self.assertGreaterEqual(len(result_payload["negation_pairs"]), 1)
        self.assertIsNone(result_payload["citation_marker"])
        understanding_result = result_payload.get("understanding")
        self.assertIsInstance(understanding_result, dict)
        verdicts = {
            item["field"]: item["verdict"]
            for item in understanding_result["field_comparisons"]
        }
        self.assertEqual(len(verdicts), 8)
        self.assertEqual(verdicts["entity"], "partial")
        self.assertIn("not_found", verdicts.values())
        self.assertIn("unresolved", verdicts.values())
        self.assertEqual(
            understanding_result["claim_artifact"]["prompt_sha256"],
            hashlib.sha256(understanding["claim"]["instructions"].encode("utf-8")).hexdigest(),
        )
        self.assertEqual(understanding_result["claim_artifact"]["provider_model_label"], "deepseek-flash")
        self.assertEqual(understanding_result["claim_artifact"]["model_version"], "unavailable")
        self.assertEqual(
            set(created["result"]["evidence_ids"]),
            {claim_evidence_id, source_evidence["evidence_id"]},
        )

        detail = self.client.get(f"/cases/{case_id}/runs/{created['run_id']}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(
            detail.json()["output_sha256"],
            created["result"]["output_sha256"],
        )

        exported = self.client.get(
            f"/cases/{case_id}/runs/{created['run_id']}/export"
        )
        self.assertEqual(exported.status_code, 200, exported.text)
        export_ok, export_errors = verify_export_bundle(exported.json())
        self.assertTrue(export_ok, export_errors)

        replayed = self.client.post(
            f"/cases/{case_id}/runs/{created['run_id']}/replay"
        )
        self.assertEqual(replayed.status_code, 200, replayed.text)
        self.assertTrue(replayed.json()["comparison"]["identical"], replayed.json())
        self.assertEqual(
            replayed.json()["replayed_output_sha256"],
            created["result"]["output_sha256"],
        )

        with self.session_factory() as session:
            manifest_row = session.execute(
                select(RunManifestRow).where(
                    RunManifestRow.tenant_id == self.tenant_id,
                    RunManifestRow.case_id == case_id,
                    RunManifestRow.run_id == created["run_id"],
                )
            ).scalar_one()
            result_row = session.execute(
                select(AssessmentResultRow).where(
                    AssessmentResultRow.tenant_id == self.tenant_id,
                    AssessmentResultRow.case_id == case_id,
                    AssessmentResultRow.run_id == created["run_id"],
                )
            ).scalar_one()
        self.assertEqual(manifest_row.profile_id, "research.claim_source_review")
        self.assertEqual(result_row.profile_result_code, "lexically_aligned")
        self.assertEqual(result_row.output_sha256, created["result"]["output_sha256"])


class AuthenticatedCommitmentProfileRunIntegrationTests(CommitmentProfileRunIntegrationTests):
    """The full case-to-export/replay flow through production session identity."""

    def register_and_accept(self, case_id, input_id, extraction, segment, reason):
        registered = self.client.post(f"/cases/{case_id}/evidence", json={
            "input_id": input_id,
            "extraction_id": extraction["extraction_id"],
            "segment_id": segment["segment_id"],
        })
        self.assertEqual(registered.status_code, 201, registered.text)
        evidence_id = registered.json()["evidence_id"]
        reviewed = self.client.post(
            f"/cases/{case_id}/evidence/{evidence_id}/review",
            json={
                "action": "accept",
                "reason": reason,
                "reviewer_id": "forged-reviewer",
                "actor_id": "forged-actor",
            },
        )
        self.assertEqual(reviewed.status_code, 201, reviewed.text)
        current = self.client.get(f"/cases/{case_id}/evidence/{evidence_id}")
        self.assertEqual(current.status_code, 200, current.text)
        self.assertEqual(current.json()["review_state"], "accepted")
        self.assertEqual(current.json()["reviewer_id"], self.actor_id)
        return current.json()

    def setUp(self):
        self.tenant_id = f"tenant-{uuid4().hex}"
        self.auth = AuthService(self.session_factory)
        self.auth.ensure_tenant(self.tenant_id, "Authenticated profile run tenant")
        self.username = f"profile-owner-{uuid4().hex[:10]}"
        user = self.auth.create_user(
            username=self.username,
            password="correct-horse-battery-2026",
            display_name="Profile run owner",
        )
        self.actor_id = user["user_id"]
        self.auth.grant_membership(
            user_id=self.actor_id,
            tenant_id=self.tenant_id,
            role="owner",
        )
        self.temp_root = tempfile.TemporaryDirectory(prefix="cee-auth-profile-run-")
        self.storage = LocalFilesystemArtifactStorage(self.temp_root.name)
        self.app = create_app(
            session_factory=self.session_factory,
            storage=self.storage,
            identity_service=self.auth,
            software_commit_sha="0123456789abcdef0123456789abcdef01234567",
        )
        session = self.auth.create_session(
            username=self.username,
            password="correct-horse-battery-2026",
            tenant_id=self.tenant_id,
        )
        self.client = TestClient(
            self.app,
            headers={"Authorization": f"Bearer {session['session_token']}"},
        )


if __name__ == "__main__":
    unittest.main()
