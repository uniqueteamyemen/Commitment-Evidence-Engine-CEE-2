"""Deterministic caveats attached by the persisted profile-run endpoint."""

from __future__ import annotations


def research_run_limitations() -> tuple[str, ...]:
    return (
        "Claim and source texts were read from accepted, source-verified evidence records at run time and frozen in the input snapshot; the client did not supply source_text.",
        "The source_outcome reflects the verified accepted evidence segment, not completeness of the entire underlying external source.",
        "Lexical token coverage is not semantic entailment, factual accuracy, source authority, or calibrated confidence.",
    )


def run_limitations(
    *,
    profile_id: str,
    profile_version: str,
    coverage_supplied: bool,
) -> tuple[str, ...]:
    limitations = [
        "C0 approval identity is server-bound: reviewer_id, approval_id, approved_at and the sealed content hash are verified against the authenticated, immutable commitment-approval record before execution.",
        f"This run endpoint executes {profile_id}/{profile_version} only. It does not execute the experimental research profile or the deferred PR #13 source-matching specification.",
    ]
    if not coverage_supplied:
        limitations.append(
            "No EvidenceCoverageContract is supplied by this run endpoint; the judge retains its existing unknown/incomplete coverage behavior."
        )
    return tuple(limitations)
