"""Evidence-bound persisted execution for the research claim/source lexical profile."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any
from uuid import uuid4

from ..evidence.service import EvidenceService
from ..platform import (
    SourceObservation,
    SourceOutcome,
    require_executable_profile,
    seal_assessment,
)
from ..runtime.contracts import RunEvidenceRef, RunManifest
from ..runtime.repository import (
    ProfileRunRepository,
    RunArtifactLineageError,
)
from ..schema import (
    canonical_bytes,
    format_timestamp,
    parse_timestamp,
    sha256_hex,
)
from .execution import (
    ProfileRunConfigurationError,
    ProfileRunInputError,
    ProfileRunIntegrityError,
)
from .research import RESEARCH_RULESET_VERSION, assess_research_claim_source
from .run_limitations import research_run_limitations

SOFTWARE_COMMIT_PATTERN = re.compile(r"[0-9a-f]{7,40}")


class ResearchProfileRunService:
    """Run the existing lexical matcher over two accepted, source-verified evidence records.

    The client supplies only two evidence IDs. Claim and source text are reloaded
    from the verified extraction lineage and frozen in the persisted run snapshot.
    """

    PROFILE_ID = "research.claim_source_review"

    def __init__(
        self,
        *,
        repository: ProfileRunRepository,
        evidence_service: EvidenceService,
        software_commit_sha: str | None,
    ) -> None:
        self.repository = repository
        self.evidence_service = evidence_service
        self.software_commit_sha = software_commit_sha

    def _validate_software_commit(self) -> str:
        if self.software_commit_sha is None:
            raise ProfileRunConfigurationError(
                "CEE_SOFTWARE_COMMIT_SHA or GITHUB_SHA must be configured before executing persisted runs"
            )
        if not isinstance(self.software_commit_sha, str) or SOFTWARE_COMMIT_PATTERN.fullmatch(
            self.software_commit_sha
        ) is None:
            raise ProfileRunConfigurationError("configured software commit SHA is invalid")
        return self.software_commit_sha

    def execute(
        self,
        *,
        tenant_id: str,
        case_id: str,
        claim_evidence_id: str,
        source_evidence_id: str,
        as_of: datetime | str,
        understanding: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        software_commit_sha = self._validate_software_commit()
        if not isinstance(claim_evidence_id, str) or not claim_evidence_id.strip():
            raise ProfileRunInputError("claim_evidence_id must be a non-empty evidence ID")
        if not isinstance(source_evidence_id, str) or not source_evidence_id.strip():
            raise ProfileRunInputError("source_evidence_id must be a non-empty evidence ID")
        if claim_evidence_id == source_evidence_id:
            raise ProfileRunInputError("claim_evidence_id and source_evidence_id must differ")

        try:
            profile = require_executable_profile(self.PROFILE_ID)
            case = self.repository.load_case(tenant_id=tenant_id, case_id=case_id)
        except ValueError as exc:
            raise ProfileRunInputError(str(exc)) from exc
        if case.profile_id != profile.profile_id or case.profile_version != profile.version:
            raise ProfileRunInputError(
                "case profile_id/profile_version does not match the executable research profile"
            )

        cutoff = parse_timestamp(as_of, "run.as_of")
        context = self.repository.load_profile_inputs(
            tenant_id=tenant_id,
            case_id=case_id,
            evidence_ids=(claim_evidence_id, source_evidence_id),
            normalization_ids=(),
        )
        evidence_rows = context["evidence_rows"]
        source_artifacts = context["source_artifacts"]
        extraction_artifacts = context["extraction_artifacts"]
        source_observations = context["source_observations"]

        evaluated_at = format_timestamp(cutoff)
        for evidence_id, row in sorted(evidence_rows.items()):
            recorded_at = parse_timestamp(row.recorded_at, "evidence.recorded_at")
            if recorded_at > cutoff:
                raise ProfileRunInputError(
                    f"evidence {evidence_id} was recorded after run.as_of"
                )
            if row.review_state != "accepted":
                raise ProfileRunInputError(
                    f"evidence {evidence_id} must have an accepted review before research evaluation"
                )
            if row.reviewed_at is None:
                raise ProfileRunInputError(
                    f"evidence {evidence_id} has no persisted review timestamp"
                )
            if parse_timestamp(row.reviewed_at, "evidence.reviewed_at") > cutoff:
                raise ProfileRunInputError(
                    f"evidence {evidence_id} was accepted after run.as_of"
                )

        inspected: dict[str, dict[str, Any]] = {}
        for evidence_id in (claim_evidence_id, source_evidence_id):
            try:
                inspected[evidence_id] = self.evidence_service.inspect_evidence(
                    tenant_id=tenant_id,
                    case_id=case_id,
                    evidence_id=evidence_id,
                )
            except Exception as exc:
                raise ProfileRunIntegrityError(
                    f"evidence {evidence_id} failed source/extraction verification"
                ) from exc

        claim_value = inspected[claim_evidence_id]["segment"].get("value")
        source_value = inspected[source_evidence_id]["segment"].get("value")
        if not isinstance(claim_value, str) or not claim_value.strip():
            raise ProfileRunInputError(
                "claim evidence must resolve to a non-empty text segment"
            )
        if not isinstance(source_value, str) or not source_value.strip():
            raise ProfileRunInputError(
                "source evidence must resolve to a non-empty text segment"
            )
        claim_text = claim_value
        source_text = source_value

        # Match the claim against the full source text (every text segment of the
        # extraction), not just the single accepted evidence segment, so a
        # web-page source is compared against its whole page rather than one block.
        try:
            source_row = evidence_rows[source_evidence_id]
            source_obs_row = source_observations[source_row.source_id]
            source_extraction_id = inspected[source_evidence_id]["extraction"]["extraction_id"]
            full_segments = self.evidence_service.list_segments(
                tenant_id=tenant_id,
                case_id=case_id,
                input_id=source_obs_row.input_id,
                extraction_id=source_extraction_id,
            )["segments"]
            text_parts = [
                segment.get("value")
                for segment in full_segments
                if isinstance(segment.get("value"), str) and segment.get("value", "").strip()
            ]
            if text_parts:
                source_text = "\n".join(text_parts)
        except Exception:
            # Keep the single accepted segment as a safe fallback.
            pass

        if understanding is not None:
            from .frozen_understanding import verify_understanding_pair
            verify_understanding_pair(
                understanding, claim_text=claim_text, source_text=source_text,
            )

        # The matched source is the accepted evidence record itself. This observation
        # describes what this run consumed; it is not a claim that the whole external
        # source was completely captured. The underlying acquisition outcome is kept
        # alongside it in the snapshot below.
        source_row = evidence_rows[source_evidence_id]
        source_reviewed_at = parse_timestamp(
            source_row.reviewed_at, "source_evidence.reviewed_at"
        )
        source_observation = SourceObservation(
            source_id=source_evidence_id,
            outcome=SourceOutcome.VALID,
            checked_at=source_reviewed_at,
            record_count=1,
            extracted_char_count=len(source_text),
        )

        evidence_refs: list[RunEvidenceRef] = []
        evidence_snapshot: list[dict[str, Any]] = []
        for evidence_id, row in sorted(evidence_rows.items()):
            provenance = row.provenance_json
            source_details = provenance["source"]
            extraction_details = provenance["extraction"]
            source_artifact = source_artifacts[source_details["artifact_id"]]
            extraction_artifact = extraction_artifacts[row.artifact_id]
            source_observation_row = source_observations[row.source_id]
            evidence_refs.append(RunEvidenceRef(
                input_id=source_observation_row.input_id,
                evidence_id=evidence_id,
                source_id=row.source_id,
                source_artifact_id=source_artifact.artifact_id,
                source_artifact_sha256=source_artifact.artifact_sha256,
                extraction_artifact_id=extraction_artifact.artifact_id,
                extraction_artifact_sha256=extraction_artifact.artifact_sha256,
                normalization_ids=(),
                review_decision_id=row.decision_id,
                review_state=row.review_state,
            ))
            evidence_snapshot.append({
                "evidence_id": evidence_id,
                "source_id": row.source_id,
                "artifact_sha256": source_artifact.artifact_sha256,
                "media_type": source_artifact.media_type,
                "locator": row.locator_json,
                "recorded_at": format_timestamp(row.recorded_at),
                "captured_at": format_timestamp(source_artifact.created_at),
                "review_state": row.review_state,
                "review_decision_id": row.decision_id,
                "reviewed_at": format_timestamp(row.reviewed_at),
                "extraction_id": extraction_details["extraction_id"],
                "extraction_artifact_sha256": extraction_artifact.artifact_sha256,
                "provenance": provenance,
                "segment": inspected[evidence_id]["segment"],
                "underlying_source_observation": {
                    "source_id": source_observation_row.source_id,
                    "source_kind": source_observation_row.source_kind,
                    "outcome": source_observation_row.outcome,
                    "checked_at": (
                        format_timestamp(source_observation_row.checked_at)
                        if source_observation_row.checked_at else None
                    ),
                    "record_count": source_observation_row.record_count,
                    "extracted_char_count": source_observation_row.extracted_char_count,
                    "failure_code": source_observation_row.failure_code,
                    "input_id": source_observation_row.input_id,
                },
            })

        profile_input = {
            "claim_evidence_id": claim_evidence_id,
            "source_evidence_id": source_evidence_id,
            "claim_text": claim_text,
            "source_text": source_text,
            "claim_text_sha256": hashlib.sha256(claim_text.encode("utf-8")).hexdigest(),
            "source_text_sha256": hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
            "source_observation": source_observation.to_dict(),
            "evidence": evidence_snapshot,
            "as_of": evaluated_at,
        }
        if understanding is not None:
            profile_input["understanding"] = understanding
        profile_input_bytes = canonical_bytes(profile_input)
        profile_input_sha256 = hashlib.sha256(profile_input_bytes).hexdigest()
        profile_input_snapshot = json.loads(profile_input_bytes.decode("utf-8"))

        run_id = f"run-{uuid4().hex}"
        result_id = f"result-{uuid4().hex}"
        assessment_id = f"assessment-{uuid4().hex}"
        result = assess_research_claim_source(
            assessment_id=assessment_id,
            claim_id=claim_evidence_id,
            claim_text=claim_text,
            source=source_observation,
            source_text=source_text,
            as_of=evaluated_at,
            evidence_ids=(claim_evidence_id, source_evidence_id),
            understanding=understanding,
        )
        result = seal_assessment(replace(
            result,
            limitations=tuple(dict.fromkeys((
                *result.limitations,
                *research_run_limitations(),
            ))),
        ))
        manifest = RunManifest(
            run_id=run_id,
            case_id=case_id,
            profile_id=profile.profile_id,
            profile_version=profile.version,
            ruleset_version=RESEARCH_RULESET_VERSION,
            as_of=cutoff,
            software_commit_sha=software_commit_sha,
            created_at=datetime.now(timezone.utc),
            inputs=(),
            evidence_refs=tuple(evidence_refs),
            profile_input_sha256=profile_input_sha256,
        )
        output_payload = result.to_dict()
        result_payload = result.result_payload
        profile_result_code = str(
            result_payload.get("match_status", result.run_status.value)
        )
        try:
            self.repository.persist_run(
                tenant_id=tenant_id,
                case_id=case_id,
                run_id=run_id,
                result_id=result_id,
                profile_result_code=profile_result_code,
                manifest_payload={
                    "manifest": manifest.to_dict(),
                    "profile_input": profile_input_snapshot,
                },
                manifest_sha256=manifest.manifest_sha256,
                as_of=cutoff,
                software_commit_sha=software_commit_sha,
                profile_id=profile.profile_id,
                profile_version=profile.version,
                ruleset_version=RESEARCH_RULESET_VERSION,
                output_payload=output_payload,
                output_sha256=result.output_sha256,
            )
        except Exception as exc:
            if isinstance(exc, (ProfileRunIntegrityError, ProfileRunInputError)):
                raise
            raise ProfileRunIntegrityError("could not persist the research profile run") from exc

        return {
            "run_id": run_id,
            "result_id": result_id,
            "manifest": manifest.to_dict(),
            "result": output_payload,
        }
