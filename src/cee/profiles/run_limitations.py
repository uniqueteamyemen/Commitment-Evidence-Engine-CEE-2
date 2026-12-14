"""Deterministic caveats attached by the persisted profile-run endpoint."""

from __future__ import annotations


def run_limitations(
    *,
    profile_id: str,
    profile_version: str,
    coverage_supplied: bool,
) -> tuple[str, ...]:
    limitations = [
        "C0 approval_id and reviewer_id are supplied in the frozen commitment snapshot; CEE verifies its content hash and source-evidence lineage but does not independently authenticate the external approver in this runtime.",
        f"This run endpoint executes {profile_id}/{profile_version} only. It does not execute the experimental research profile or the deferred PR #13 source-matching specification.",
    ]
    if not coverage_supplied:
        limitations.append(
            "No EvidenceCoverageContract is supplied by this run endpoint; the judge retains its existing unknown/incomplete coverage behavior."
        )
    return tuple(limitations)
