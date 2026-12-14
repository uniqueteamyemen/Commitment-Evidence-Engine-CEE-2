"""Deterministic export of a persisted profile run for human and machine use."""

from __future__ import annotations

import json
from typing import Any

from ..schema import sha256_hex

EXPORT_FORMAT = "cee.profile-run-export/1.0"


class RunExportIntegrityError(RuntimeError):
    """A stored run cannot be exported because its hash chain is inconsistent."""


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _md(value: Any) -> str:
    if value is None:
        return "-"
    return str(value).replace("|", "\\|").replace("\n", " ")


def _bullets(values: Any) -> str:
    if not values:
        return "- (none)"
    return "\n".join(f"- {item}" for item in values)


def _manifest_body(manifest: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in manifest.items() if key != "manifest_sha256"}


def _result_body(result: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in result.items() if key != "output_sha256"}


def verify_export_bundle(bundle: Any) -> tuple[bool, list[str]]:
    """Recompute the export hash chain without reading repository state."""
    errors: list[str] = []
    if not isinstance(bundle, dict):
        return False, ["bundle is not a JSON object"]
    if bundle.get("format") != EXPORT_FORMAT:
        errors.append("unexpected export format")
    package = bundle.get("package")
    if not isinstance(package, dict):
        return False, errors + ["package is missing"]
    if sha256_hex(package) != bundle.get("package_sha256"):
        errors.append("package_sha256 does not match package")

    manifest = package.get("manifest")
    profile_input = package.get("profile_input")
    result = package.get("result")
    if not isinstance(manifest, dict):
        errors.append("package.manifest is missing")
        return False, errors
    if not isinstance(profile_input, dict):
        errors.append("package.profile_input is missing")
    if not isinstance(result, dict):
        errors.append("package.result is missing")

    manifest_sha256 = manifest.get("manifest_sha256")
    if sha256_hex(_manifest_body(manifest)) != manifest_sha256:
        errors.append("manifest_sha256 does not match manifest body")
    if (
        isinstance(profile_input, dict)
        and sha256_hex(profile_input) != manifest.get("profile_input_sha256")
    ):
        errors.append("profile_input_sha256 does not match profile_input")
    if isinstance(result, dict):
        if sha256_hex(_result_body(result)) != result.get("output_sha256"):
            errors.append("output_sha256 does not match result body")
    return (len(errors) == 0), errors


def render_run_report(
    manifest: dict[str, Any],
    profile_input: dict[str, Any],
    result: dict[str, Any],
) -> str:
    """Render an auditable human report from the stored run snapshot only."""
    payload = result.get("result_payload")
    if not isinstance(payload, dict):
        payload = {}
    dimensions = payload.get("dimensions")
    if not isinstance(dimensions, dict):
        dimensions = {}
    coverage = payload.get("coverage")
    if not isinstance(coverage, dict):
        coverage = {}
    commitment = profile_input.get("commitment")
    if not isinstance(commitment, dict):
        commitment = {}
    evidence = profile_input.get("evidence")
    if not isinstance(evidence, list):
        evidence = []
    normalizations = profile_input.get("normalizations")
    if not isinstance(normalizations, list):
        normalizations = []
    input_snapshots = profile_input.get("input_snapshots")
    if not isinstance(input_snapshots, list):
        input_snapshots = []

    lines = [
        "# CEE Run Export Report",
        "",
        "## Identity",
        f"- Run: `{_md(manifest.get('run_id'))}`",
        f"- Case: `{_md(manifest.get('case_id'))}`",
        f"- Profile: `{_md(manifest.get('profile_id'))}/{_md(manifest.get('profile_version'))}`",
        f"- Ruleset: `{_md(manifest.get('ruleset_version'))}`",
        f"- As of: `{_md(manifest.get('as_of'))}`",
        f"- Created at: `{_md(manifest.get('created_at'))}`",
        f"- Software commit: `{_md(manifest.get('software_commit_sha'))}`",
        f"- Manifest SHA-256: `{_md(manifest.get('manifest_sha256'))}`",
        f"- Profile input SHA-256: `{_md(manifest.get('profile_input_sha256'))}`",
        f"- Output SHA-256: `{_md(result.get('output_sha256'))}`",
        "",
        "## Result",
        f"- Run status: `{_md(result.get('run_status'))}`",
        f"- Primary status: `{_md(payload.get('primary_status'))}`",
        f"- Commitment state: `{_md(dimensions.get('commitment_state'))}`",
        f"- Execution state: `{_md(dimensions.get('execution_state'))}`",
        f"- Blocker attribution: `{_md(dimensions.get('blocker_attribution'))}`",
        f"- Timing state: `{_md(dimensions.get('timing_state'))}`",
        f"- Execution quantity: `{_md(payload.get('execution_quantity'))}`",
        f"- Target quantity: `{_md(payload.get('target_quantity'))}`",
        "",
        "## Reasons",
        "### reason_codes",
        _bullets(payload.get("reason_codes")),
        "",
        "### missing",
        _bullets(payload.get("missing")),
        "",
        "### conflicts",
        _bullets(payload.get("conflicts")),
        "",
        "## Coverage",
        f"- State: `{_md(coverage.get('state'))}`",
        f"- Contract: `{_md(coverage.get('contract_id'))}`",
        "### Coverage limits",
        _bullets(coverage.get("limits")),
        "",
        "## Commitment",
        f"- commitment_id: `{_md(commitment.get('commitment_id'))}`",
        f"- version_id: `{_md(commitment.get('version_id'))}`",
        f"- statement_text: {_md(commitment.get('statement_text'))}",
        f"- approval_id: `{_md(commitment.get('approval_id'))}`",
        f"- reviewer_id: `{_md(commitment.get('reviewer_id'))}`",
        f"- source_evidence_id: `{_md(commitment.get('source_evidence_id'))}`",
        f"- source_locator: `{_md(_canonical_json(commitment.get('source_locator')))}`",
        "",
        "## Inputs and source observations",
        "| Input | Kind | Original name / URI | Source state as of | Submitted at |",
        "|---|---|---|---|---|",
    ]
    for item in input_snapshots:
        if not isinstance(item, dict):
            continue
        input_label = item.get("original_name") or item.get("source_uri") or item.get("input_id")
        lines.append(
            "| `{}` | {} | {} | `{}` | {} |".format(
                _md(item.get("input_id")),
                _md(item.get("kind")),
                _md(input_label),
                _md(item.get("source_state")),
                _md(item.get("submitted_at")),
            )
        )
        observations = item.get("source_observations")
        if isinstance(observations, list):
            for observation in observations:
                if not isinstance(observation, dict):
                    continue
                lines.append(
                    "  - Observation `{}`: outcome=`{}`, checked_at=`{}`, failure=`{}`, HTTP=`{}`, records=`{}`".format(
                        _md(observation.get("source_id")),
                        _md(observation.get("outcome")),
                        _md(observation.get("checked_at")),
                        _md(observation.get("failure_code")),
                        _md(observation.get("http_status")),
                        _md(observation.get("record_count")),
                    )
                )
        artifacts = item.get("artifacts")
        if isinstance(artifacts, list):
            for artifact in artifacts:
                if isinstance(artifact, dict):
                    lines.append(
                        "  - Artifact `{}`: relation=`{}`, SHA-256=`{}`, media={}, bytes={}".format(
                            _md(artifact.get("artifact_id")),
                            _md(artifact.get("relation_kind")),
                            _md(artifact.get("artifact_sha256")),
                            _md(artifact.get("media_type")),
                            _md(artifact.get("byte_length")),
                        )
                    )
    lines.extend([
        "",
        "## Evidence and locators",
        "| Evidence | Source | Media type | Locator | Review state | Review decision |",
        "|---|---|---|---|---|---|",
    ])
    for item in evidence:
        if not isinstance(item, dict):
            continue
        lines.append(
            "| `{}` | `{}` | {} | `{}` | {} | {} |".format(
                _md(item.get("evidence_id")),
                _md(item.get("source_id")),
                _md(item.get("media_type")),
                _md(_canonical_json(item.get("locator"))),
                _md(item.get("review_state")),
                _md(item.get("decision_id")),
            )
        )
    lines.extend([
        "",
        "## Normalizations",
        "| Normalization | Evidence | Value path | Normalizer | Output SHA-256 | Source locator |",
        "|---|---|---|---|---|---|",
    ])
    for item in normalizations:
        if not isinstance(item, dict):
            continue
        lines.append(
            "| `{}` | `{}` | {} | `{}`@{} | `{}` | `{}` |".format(
                _md(item.get("normalization_id")),
                _md(item.get("evidence_id")),
                _md(item.get("value_path")),
                _md(item.get("normalizer_id")),
                _md(item.get("normalizer_version")),
                _md(item.get("output_sha256")),
                _md(_canonical_json(item.get("source_locator"))),
            )
        )
    lines.extend([
        "",
        "## Caveats and limitations",
        "### Warnings",
        _bullets(result.get("warnings")),
        "",
        "### Limitations",
        _bullets(result.get("limitations")),
        "",
    ])
    return "\n".join(lines)


def build_export_bundle(manifest_row: Any, result_row: Any) -> dict[str, Any]:
    """Build a verifiable export from the stored manifest/input/result pair."""
    stored = manifest_row.payload_json
    if not isinstance(stored, dict):
        raise RunExportIntegrityError("stored run payload is not a JSON object")
    manifest = stored.get("manifest")
    profile_input = stored.get("profile_input")
    if not isinstance(manifest, dict) or not isinstance(profile_input, dict):
        raise RunExportIntegrityError("stored run payload is missing its manifest or profile input")
    output = result_row.output_json
    if not isinstance(output, dict):
        raise RunExportIntegrityError("stored assessment result is not a JSON object")

    manifest_sha256 = manifest.get("manifest_sha256")
    if (
        manifest_sha256 != manifest_row.manifest_sha256
        or sha256_hex(_manifest_body(manifest)) != manifest_sha256
    ):
        raise RunExportIntegrityError("stored manifest digest does not match")
    if manifest.get("profile_input_sha256") != sha256_hex(profile_input):
        raise RunExportIntegrityError("stored profile input digest does not match")
    if (
        output.get("output_sha256") != result_row.output_sha256
        or sha256_hex(_result_body(output)) != result_row.output_sha256
    ):
        raise RunExportIntegrityError("stored result digest does not match")

    package = {
        "manifest": manifest,
        "profile_input": profile_input,
        "result": output,
        "result_id": result_row.result_id,
    }
    return {
        "format": EXPORT_FORMAT,
        "run_id": manifest.get("run_id"),
        "case_id": manifest.get("case_id"),
        "profile_id": manifest.get("profile_id"),
        "profile_version": manifest.get("profile_version"),
        "ruleset_version": manifest.get("ruleset_version"),
        "as_of": manifest.get("as_of"),
        "created_at": manifest.get("created_at"),
        "software_commit_sha": manifest.get("software_commit_sha"),
        "source": {
            "manifest_sha256": manifest.get("manifest_sha256"),
            "profile_input_sha256": manifest.get("profile_input_sha256"),
            "output_sha256": output.get("output_sha256"),
            "result_id": result_row.result_id,
        },
        "package": package,
        "package_sha256": sha256_hex(package),
        "report_markdown": render_run_report(manifest, profile_input, output),
    }
