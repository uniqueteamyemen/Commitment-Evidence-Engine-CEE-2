"""Deterministic replay of a persisted profile run from its stored snapshot only."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from ..judge import RULESET_VERSION
from ..platform import (
    ProfileLifecycle,
    SourceObservation,
    get_profile,
    seal_assessment,
)
from ..schema import (
    EvidenceCoverageContract,
    EvidenceRecord,
    FrozenCommitment,
    NormalizedSignal,
    QuantityThreshold,
    sha256_hex,
    validate_commitment,
)
from .commitment import assess_commitment
from .research import RESEARCH_RULESET_VERSION, assess_research_claim_source
from .run_limitations import research_run_limitations, run_limitations

REPLAY_FORMAT = "cee.profile-run-replay/1.0"
SUPPORTED_PROFILE_ID = "commitment.quantity_threshold"
RESEARCH_PROFILE_ID = "research.claim_source_review"


class ReplayIntegrityError(RuntimeError):
    """The stored run snapshot is inconsistent and cannot be replayed."""


class ReplayVersionMismatchError(RuntimeError):
    """The recorded profile or ruleset version is not implemented by this code."""


def _manifest_body(manifest: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in manifest.items() if key != "manifest_sha256"}


def _result_body(result: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in result.items() if key != "output_sha256"}


def _parse_commitment(payload: Any) -> FrozenCommitment:
    if not isinstance(payload, dict):
        raise ReplayIntegrityError("stored commitment is not a JSON object")
    values = dict(payload)
    criterion = values.get("criterion")
    if not isinstance(criterion, dict):
        raise ReplayIntegrityError("stored commitment is missing its criterion")
    values["criterion"] = QuantityThreshold(**criterion)
    try:
        commitment = FrozenCommitment(**values)
        validate_commitment(commitment)
    except (TypeError, ValueError) as exc:
        raise ReplayIntegrityError("stored commitment is invalid") from exc
    return commitment


def _parse_evidence(items: Any) -> tuple[EvidenceRecord, ...]:
    if not isinstance(items, list):
        raise ReplayIntegrityError("stored evidence is not a JSON list")
    try:
        return tuple(EvidenceRecord(**item) for item in items)
    except (TypeError, ValueError) as exc:
        raise ReplayIntegrityError("stored evidence is invalid") from exc


def _parse_signals(items: Any) -> tuple[NormalizedSignal, ...]:
    if not isinstance(items, list):
        raise ReplayIntegrityError("stored signals is not a JSON list")
    try:
        return tuple(NormalizedSignal(**item) for item in items)
    except (TypeError, ValueError) as exc:
        raise ReplayIntegrityError("stored signals are invalid") from exc


def _parse_coverage(payload: Any) -> EvidenceCoverageContract | None:
    if payload is None:
        return None
    if not isinstance(payload, dict):
        raise ReplayIntegrityError("stored coverage contract is not a JSON object")
    try:
        return EvidenceCoverageContract(**payload)
    except (TypeError, ValueError) as exc:
        raise ReplayIntegrityError("stored coverage contract is invalid") from exc


def _diff(original: Any, replayed: Any, path: str = "$") -> list[dict[str, Any]]:
    if type(original) is not type(replayed):
        return [{"path": path, "original": original, "replayed": replayed}]
    if isinstance(original, dict):
        differences: list[dict[str, Any]] = []
        for key in sorted(set(original) | set(replayed)):
            child = f"{path}.{key}"
            if key not in original:
                differences.append({"path": child, "original": None, "replayed": replayed[key]})
            elif key not in replayed:
                differences.append({"path": child, "original": original[key], "replayed": None})
            else:
                differences.extend(_diff(original[key], replayed[key], child))
        return differences
    if isinstance(original, list):
        differences = []
        if len(original) != len(replayed):
            differences.append({
                "path": path,
                "original": original,
                "replayed": replayed,
            })
            return differences
        for index, (left, right) in enumerate(zip(original, replayed)):
            differences.extend(_diff(left, right, f"{path}[{index}]"))
        return differences
    if original != replayed:
        return [{"path": path, "original": original, "replayed": replayed}]
    return []


def replay_commitment_run(manifest_row: Any, result_row: Any) -> dict[str, Any]:
    """Re-evaluate the stored commitment snapshot without loading new state."""
    stored = manifest_row.payload_json
    if not isinstance(stored, dict):
        raise ReplayIntegrityError("stored run payload is not a JSON object")
    manifest = stored.get("manifest")
    profile_input = stored.get("profile_input")
    if not isinstance(manifest, dict) or not isinstance(profile_input, dict):
        raise ReplayIntegrityError("stored run payload is missing its manifest or profile input")
    output = result_row.output_json
    if not isinstance(output, dict):
        raise ReplayIntegrityError("stored assessment result is not a JSON object")

    manifest_sha256 = manifest.get("manifest_sha256")
    if (
        manifest_sha256 != manifest_row.manifest_sha256
        or sha256_hex(_manifest_body(manifest)) != manifest_sha256
    ):
        raise ReplayIntegrityError("stored manifest digest does not match")
    if manifest.get("profile_input_sha256") != sha256_hex(profile_input):
        raise ReplayIntegrityError("stored profile input digest does not match")
    if (
        output.get("output_sha256") != result_row.output_sha256
        or sha256_hex(_result_body(output)) != result_row.output_sha256
    ):
        raise ReplayIntegrityError("stored result digest does not match")

    profile_id = manifest.get("profile_id")
    profile_version = manifest.get("profile_version")
    ruleset_version = manifest.get("ruleset_version")
    if profile_id != SUPPORTED_PROFILE_ID:
        raise ReplayVersionMismatchError(
            f"replay has no evaluator for profile {profile_id!r}"
        )
    profile = get_profile(profile_id)
    if profile.lifecycle is not ProfileLifecycle.IMPLEMENTED:
        raise ReplayVersionMismatchError(
            f"profile {profile_id!r} is {profile.lifecycle.value}; replay requires an implemented profile"
        )
    if profile.version != profile_version:
        raise ReplayVersionMismatchError(
            f"recorded profile version {profile_version!r} is not the implemented version {profile.version!r}"
        )
    if ruleset_version != RULESET_VERSION:
        raise ReplayVersionMismatchError(
            f"recorded ruleset version {ruleset_version!r} is not implemented; current code is {RULESET_VERSION!r}"
        )
    if output.get("profile_id") != profile_id or output.get("profile_version") != profile_version:
        raise ReplayIntegrityError("stored result profile does not match the manifest")

    assessment_id = output.get("assessment_id")
    if not isinstance(assessment_id, str) or not assessment_id.strip():
        raise ReplayIntegrityError("stored result is missing its assessment_id")

    commitment = _parse_commitment(profile_input.get("commitment"))
    evidence = _parse_evidence(profile_input.get("evidence"))
    signals = _parse_signals(profile_input.get("signals"))
    coverage = _parse_coverage(profile_input.get("coverage"))
    as_of = profile_input.get("as_of")
    if not isinstance(as_of, str):
        raise ReplayIntegrityError("stored profile input is missing its as_of")

    replayed_envelope = assess_commitment(
        assessment_id=assessment_id,
        commitment=commitment,
        evidence=evidence,
        signals=signals,
        coverage=coverage,
        as_of=as_of,
        ruleset_version=ruleset_version,
    )
    replayed_envelope = seal_assessment(replace(
        replayed_envelope,
        limitations=tuple(dict.fromkeys((
            *replayed_envelope.limitations,
            *run_limitations(
                profile_id=profile_id,
                profile_version=profile_version,
                coverage_supplied=coverage is not None,
            ),
        ))),
    ))
    replayed = replayed_envelope.to_dict()
    differences = _diff(output, replayed)
    identical = not differences
    reason = (
        "the stored snapshot reproduced the recorded result exactly"
        if identical
        else "re-evaluating the stored snapshot with the recorded profile and ruleset versions produced a different result"
    )
    return {
        "format": REPLAY_FORMAT,
        "run_id": manifest.get("run_id"),
        "case_id": manifest.get("case_id"),
        "profile_id": profile_id,
        "profile_version": profile_version,
        "ruleset_version": ruleset_version,
        "manifest_sha256": manifest_sha256,
        "profile_input_sha256": manifest.get("profile_input_sha256"),
        "original_output_sha256": output.get("output_sha256"),
        "replayed_output_sha256": replayed.get("output_sha256"),
        "comparison": {
            "identical": identical,
            "differences": differences,
            "reason": reason,
        },
        "replayed_result": replayed,
        "input_source": "stored manifest/profile_input only; no new repository state and no source refetch",
    }


def replay_research_run(manifest_row: Any, result_row: Any) -> dict[str, Any]:
    """Re-evaluate the stored research snapshot without reading new evidence."""
    stored = manifest_row.payload_json
    if not isinstance(stored, dict):
        raise ReplayIntegrityError("stored run payload is not a JSON object")
    manifest = stored.get("manifest")
    profile_input = stored.get("profile_input")
    if not isinstance(manifest, dict) or not isinstance(profile_input, dict):
        raise ReplayIntegrityError("stored run payload is missing its manifest or profile input")
    output = result_row.output_json
    if not isinstance(output, dict):
        raise ReplayIntegrityError("stored assessment result is not a JSON object")
    manifest_sha256 = manifest.get("manifest_sha256")
    if (
        manifest_sha256 != manifest_row.manifest_sha256
        or sha256_hex(_manifest_body(manifest)) != manifest_sha256
    ):
        raise ReplayIntegrityError("stored manifest digest does not match")
    if manifest.get("profile_input_sha256") != sha256_hex(profile_input):
        raise ReplayIntegrityError("stored profile input digest does not match")
    if (
        output.get("output_sha256") != result_row.output_sha256
        or sha256_hex(_result_body(output)) != result_row.output_sha256
    ):
        raise ReplayIntegrityError("stored result digest does not match")

    profile_id = manifest.get("profile_id")
    profile_version = manifest.get("profile_version")
    ruleset_version = manifest.get("ruleset_version")
    if profile_id != RESEARCH_PROFILE_ID:
        raise ReplayVersionMismatchError(f"replay has no research evaluator for profile {profile_id!r}")
    profile = get_profile(profile_id)
    if profile.lifecycle is not ProfileLifecycle.IMPLEMENTED:
        raise ReplayVersionMismatchError(
            f"profile {profile_id!r} is {profile.lifecycle.value}; replay requires an implemented profile"
        )
    if profile.version != profile_version:
        raise ReplayVersionMismatchError(
            f"recorded profile version {profile_version!r} is not the implemented version {profile.version!r}"
        )
    if ruleset_version != RESEARCH_RULESET_VERSION:
        raise ReplayVersionMismatchError(
            f"recorded ruleset version {ruleset_version!r} is not implemented; current code is {RESEARCH_RULESET_VERSION!r}"
        )
    if output.get("profile_id") != profile_id or output.get("profile_version") != profile_version:
        raise ReplayIntegrityError("stored result profile does not match the manifest")

    assessment_id = output.get("assessment_id")
    claim_id = profile_input.get("claim_evidence_id")
    claim_text = profile_input.get("claim_text")
    source_text = profile_input.get("source_text")
    source_payload = profile_input.get("source_observation")
    understanding = profile_input.get("understanding")
    as_of = profile_input.get("as_of")
    evidence_ids = output.get("evidence_ids")
    if not isinstance(assessment_id, str) or not assessment_id.strip():
        raise ReplayIntegrityError("stored result is missing its assessment_id")
    if not isinstance(claim_id, str) or not isinstance(claim_text, str) or not isinstance(source_text, str):
        raise ReplayIntegrityError("stored research evidence text is missing")
    if not isinstance(source_payload, dict) or not isinstance(as_of, str):
        raise ReplayIntegrityError("stored research source observation is missing")
    if not isinstance(evidence_ids, list) or not all(isinstance(item, str) for item in evidence_ids):
        raise ReplayIntegrityError("stored research evidence_ids are invalid")
    try:
        source = SourceObservation(**source_payload)
    except (TypeError, ValueError) as exc:
        raise ReplayIntegrityError("stored research source observation is invalid") from exc

    replayed_envelope = assess_research_claim_source(
        assessment_id=assessment_id,
        claim_id=claim_id,
        claim_text=claim_text,
        source=source,
        source_text=source_text,
        as_of=as_of,
        evidence_ids=tuple(evidence_ids),
        understanding=understanding,
    )
    replayed_envelope = seal_assessment(replace(
        replayed_envelope,
        limitations=tuple(dict.fromkeys((
            *replayed_envelope.limitations,
            *research_run_limitations(),
        ))),
    ))
    replayed = replayed_envelope.to_dict()
    differences = _diff(output, replayed)
    identical = not differences
    reason = (
        "the stored snapshot reproduced the recorded result exactly"
        if identical
        else "re-evaluating the stored research snapshot with the recorded profile and ruleset versions produced a different result"
    )
    return {
        "format": REPLAY_FORMAT,
        "run_id": manifest.get("run_id"),
        "case_id": manifest.get("case_id"),
        "profile_id": profile_id,
        "profile_version": profile_version,
        "ruleset_version": ruleset_version,
        "manifest_sha256": manifest_sha256,
        "profile_input_sha256": manifest.get("profile_input_sha256"),
        "original_output_sha256": output.get("output_sha256"),
        "replayed_output_sha256": replayed.get("output_sha256"),
        "comparison": {
            "identical": identical,
            "differences": differences,
            "reason": reason,
        },
        "replayed_result": replayed,
        "input_source": "stored manifest/profile_input only; no new repository state and no source refetch",
    }


def replay_stored_run(manifest_row: Any, result_row: Any) -> dict[str, Any]:
    """Dispatch replay by the profile recorded in the stored manifest."""
    stored = manifest_row.payload_json
    if not isinstance(stored, dict) or not isinstance(stored.get("manifest"), dict):
        raise ReplayIntegrityError("stored run payload is missing its manifest")
    profile_id = stored["manifest"].get("profile_id")
    if profile_id == SUPPORTED_PROFILE_ID:
        return replay_commitment_run(manifest_row, result_row)
    if profile_id == RESEARCH_PROFILE_ID:
        return replay_research_run(manifest_row, result_row)
    raise ReplayVersionMismatchError(f"replay has no evaluator for profile {profile_id!r}")
