"""Experimental research profile: transparent claim-to-source lexical review.

This profile ports the deterministic token, numeric-anchor, and phrase-anchor
checks used by the frozen Obama-juncture Evidence Gate. The score is lexical
coverage only; it is not semantic entailment, factual accuracy, or confidence.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import hashlib
from typing import Any, Iterable

from ..platform import (
    AssessmentEnvelope,
    AssessmentRunStatus,
    SourceObservation,
    SourceOutcome,
    get_profile,
    seal_assessment,
)
from ..schema import canonical_bytes, sha256_hex


RESEARCH_RULESET_VERSION = "research-lexical/0.2"

# Graduated coverage bands (Obama Evidence Gate uses 0.65 for "passed").
COVERAGE_ALIGNED_THRESHOLD_PERMILLE = 650
COVERAGE_PARTIAL_THRESHOLD_PERMILLE = 300


def _match_status(coverage_permille: int) -> str:
    if coverage_permille >= COVERAGE_ALIGNED_THRESHOLD_PERMILLE:
        return "lexically_aligned"
    if coverage_permille >= COVERAGE_PARTIAL_THRESHOLD_PERMILLE:
        return "partial_alignment"
    return "lexical_gaps"

DEFAULT_STOP_WORDS = frozenset({
    "the", "and", "for", "during", "with", "from", "that", "this", "was", "were",
    "his", "her", "their", "على", "في", "من", "إلى", "عن", "الذي", "التي",
})

TOKEN_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9-]{2,}|[\u0600-\u06ff]{3,}|\b\d+(?:-\d+)?\b")
NUMBER_PATTERN = re.compile(r"\b\d+(?:-\d+)?\b")
LATIN_WORD_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9-]*")
_CITATION_MARKER_RE = re.compile(r"[\u0600-\u06ff]\.(\d{1,2})(?!\d)")


def extract_citation_markers(text: str) -> list[dict[str, Any]]:
    """Locate inline citation markers like ``الخصم.4`` (value + digit offsets)."""
    if not isinstance(text, str):
        return []
    markers = []
    for match in _CITATION_MARKER_RE.finditer(text):
        markers.append({
            "value": match.group(1),
            "start_offset": match.start(1),
            "end_offset": match.end(1),
        })
    return markers


def _blank_citation_markers(text: str) -> str:
    """Blank out citation digits (keeps string length/offsets unchanged)."""
    return _CITATION_MARKER_RE.sub(
        lambda m: m.group(0)[:m.start(1) - m.start(0)] + " " * len(m.group(1)),
        text,
    )


@dataclass(frozen=True)
class ClaimSourceMatch:
    claim_id: str
    source_id: str
    source_outcome: str
    match_status: str
    lexical_coverage_permille: int | None
    matched_tokens: tuple[str, ...]
    missing_tokens: tuple[str, ...]
    missing_numeric_anchors: tuple[str, ...]
    phrase_anchor: str | None
    assessment_boundary: str = "lexical_alignment_only_not_entailment"
    coverage_basis: str = "lexical"
    anchor_coverage_permille: int | None = None
    anchors_matched: tuple[str, ...] = ()
    anchors_missing: tuple[str, ...] = ()
    anchors_total: int | None = None
    citation_marker: dict[str, Any] | None = None
    citation_markers: tuple[dict[str, Any], ...] = ()
    negation_pairs: tuple[dict[str, Any], ...] = ()
    negation_agrees: bool | None = None
    negation_unresolved_sentences: tuple[str, ...] = ()
    negation_not_assessed_sentences: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim_id": self.claim_id,
            "source_id": self.source_id,
            "source_outcome": self.source_outcome,
            "match_status": self.match_status,
            "lexical_coverage_permille": self.lexical_coverage_permille,
            "lexical_coverage_percent": (
                f"{self.lexical_coverage_permille // 10}.{self.lexical_coverage_permille % 10}%" if self.lexical_coverage_permille is not None else None
            ),
            "matched_tokens": list(self.matched_tokens),
            "missing_tokens": list(self.missing_tokens),
            "missing_numeric_anchors": list(self.missing_numeric_anchors),
            "phrase_anchor": self.phrase_anchor,
            "assessment_boundary": self.assessment_boundary,
            "coverage_basis": self.coverage_basis,
            "anchor_coverage_permille": self.anchor_coverage_permille,
            "anchors_matched": list(self.anchors_matched),
            "anchors_missing": list(self.anchors_missing),
            "anchors_total": self.anchors_total,
            "citation_marker": self.citation_marker,
            "citation_markers": list(self.citation_markers),
            "negation_pairs": list(self.negation_pairs),
            "negation_agrees": self.negation_agrees,
            "negation_unresolved_sentences": list(self.negation_unresolved_sentences),
            "negation_not_assessed_sentences": list(self.negation_not_assessed_sentences),
        }


def tokenize(text: str, stop_words: Iterable[str] = DEFAULT_STOP_WORDS) -> frozenset[str]:
    """Extract stable English/Arabic tokens; no stemming or semantic model is used."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    stop = {item.casefold() for item in stop_words}
    return frozenset(token.casefold() for token in TOKEN_PATTERN.findall(text) if token.casefold() not in stop)


_ARABIC_SCRIPT = re.compile(r"[\u0600-\u06ff]")


def _has_arabic(text: str) -> bool:
    return bool(_ARABIC_SCRIPT.search(text))


def lexical_match(
    claim_text: str,
    source_text: str,
    *,
    stop_words: Iterable[str] = DEFAULT_STOP_WORDS,
) -> dict[str, Any]:
    """Return token coverage and explicit anchors without claiming entailment."""
    if not isinstance(claim_text, str) or not claim_text.strip():
        raise ValueError("claim_text must be non-empty")
    if not isinstance(source_text, str) or not source_text.strip():
        raise ValueError("source_text must be non-empty")

    stop_words = tuple(stop_words)
    markers = extract_citation_markers(claim_text)
    # A citation marker (e.g. الخصم.4) is a pointer, not content; blank the
    # digits before tokenising so it never counts as an anchor or token.
    cleaned_claim = _blank_citation_markers(claim_text)
    claim_tokens = tokenize(cleaned_claim, stop_words)
    present = tokenize(source_text, stop_words)
    cross_lingual = _has_arabic(claim_text) != _has_arabic(source_text)

    numeric_anchors = sorted(set(NUMBER_PATTERN.findall(cleaned_claim)))
    source_numbers = set(NUMBER_PATTERN.findall(source_text))
    missing_numbers = [number for number in numeric_anchors if number not in source_numbers]

    # Kept compatible with the Obama Evidence Gate's phrase-anchor rule.
    words = LATIN_WORD_PATTERN.findall(cleaned_claim)
    source_fold = source_text.casefold()
    phrase_anchor = ""
    for size in (7, 6, 5, 4, 3):
        for start in range(max(0, len(words) - size + 1)):
            candidate = " ".join(words[start:start + size])
            if len(tokenize(candidate, stop_words)) >= 3 and candidate.casefold() in source_fold:
                phrase_anchor = candidate
                break
        if phrase_anchor:
            break

    if cross_lingual:
        # Arabic words cannot be compared token-for-token with an English
        # source, so Arabic content coverage is NOT measured. Only
        # script-neutral anchors (Latin acronyms/brand names and numbers) are
        # checked. This must never be reported as lexical content alignment.
        anchors = frozenset(t for t in claim_tokens if not _ARABIC_SCRIPT.search(t))
        matched_anchors = sorted(anchors & present)
        missing_anchors = sorted(anchors - present)
        anchor_permille = (
            (len(matched_anchors) * 1000 + len(anchors) // 2) // len(anchors)
            if anchors else 0
        )
        return {
            "coverage_basis": "anchors_only",
            "lexical_coverage_permille": None,
            "anchor_coverage_permille": anchor_permille,
            "anchors_total": len(anchors),
            "anchors_matched": matched_anchors[:30],
            "anchors_missing": missing_anchors[:30],
            "matched_tokens": matched_anchors[:30],
            "missing_tokens": missing_anchors[:30],
            "missing_numeric_anchors": missing_numbers,
            "phrase_anchor": phrase_anchor or None,
            "citation_marker": markers[0] if markers else None,
            "citation_markers": markers,
        }

    required = claim_tokens
    matched = sorted(required & present)
    missing = sorted(required - present)
    score_permille = ((len(matched) * 1000 + len(required) // 2) // len(required)) if required else 0
    return {
        "coverage_basis": "lexical",
        "lexical_coverage_permille": score_permille,
        "matched_tokens": matched[:30],
        "missing_tokens": missing[:30],
        "missing_numeric_anchors": missing_numbers,
        "phrase_anchor": phrase_anchor or None,
        "citation_marker": markers[0] if markers else None,
        "citation_markers": markers,
    }


def review_claim_source(
    *,
    claim_id: str,
    claim_text: str,
    source: SourceObservation,
    source_text: str | None,
    stop_words: Iterable[str] = DEFAULT_STOP_WORDS,
) -> ClaimSourceMatch:
    """Review the source state first, then compute lexical evidence when possible."""
    if not isinstance(claim_id, str) or not claim_id.strip():
        raise ValueError("claim_id must be non-empty")
    if not isinstance(source, SourceObservation):
        raise TypeError("source must be SourceObservation")
    if not isinstance(claim_text, str) or not claim_text.strip():
        raise ValueError("claim_text must be non-empty")

    text = source_text or ""
    markers = extract_citation_markers(claim_text)
    marker_fields = {
        "citation_marker": markers[0] if markers else None,
        "citation_markers": tuple(markers),
    }
    if source.outcome in {SourceOutcome.NOT_CHECKED, SourceOutcome.UNAVAILABLE, SourceOutcome.FETCH_FAILED, SourceOutcome.EXTRACTION_FAILED}:
        if text.strip():
            raise ValueError("source text cannot be supplied when source was not available")
        return ClaimSourceMatch(
            claim_id, source.source_id, source.outcome.value, source.outcome.value,
            None, (), tuple(sorted(tokenize(_blank_citation_markers(claim_text), stop_words))),
            tuple(sorted(set(NUMBER_PATTERN.findall(_blank_citation_markers(claim_text))))), None,
            coverage_basis="not_available",
            **marker_fields,
        )

    if source.outcome == SourceOutcome.EMPTY:
        if text.strip():
            raise ValueError("source_empty cannot carry extracted text")
        return ClaimSourceMatch(
            claim_id, source.source_id, source.outcome.value, "source_empty",
            None, (), tuple(sorted(tokenize(_blank_citation_markers(claim_text), stop_words))),
            tuple(sorted(set(NUMBER_PATTERN.findall(_blank_citation_markers(claim_text))))), None,
            coverage_basis="not_available",
            **marker_fields,
        )

    if not text.strip():
        raise ValueError("source_valid/source_partial requires non-empty source_text")

    matched = lexical_match(claim_text, text, stop_words=stop_words)
    if source.outcome == SourceOutcome.PARTIAL:
        match_status = "source_partial"
    elif matched["coverage_basis"] == "anchors_only":
        # Cross-lingual: only Latin/numeric anchors were compared, not content.
        match_status = "anchors_only"
    else:
        match_status = _match_status(matched["lexical_coverage_permille"])

    # Sentence-scoped structural check (negation, etc.) on the official path.
    from ..extraction.content_understanding import build_content_frame, match_frames
    frames = match_frames(
        build_content_frame(" ".join(claim_text.split())),
        build_content_frame(" ".join(text.split())),
    )
    return ClaimSourceMatch(
        claim_id=claim_id,
        source_id=source.source_id,
        source_outcome=source.outcome.value,
        match_status=match_status,
        lexical_coverage_permille=matched["lexical_coverage_permille"],
        matched_tokens=tuple(matched["matched_tokens"]),
        missing_tokens=tuple(matched["missing_tokens"]),
        missing_numeric_anchors=tuple(matched["missing_numeric_anchors"]),
        phrase_anchor=matched["phrase_anchor"],
        coverage_basis=matched["coverage_basis"],
        anchor_coverage_permille=matched.get("anchor_coverage_permille"),
        anchors_matched=tuple(matched.get("anchors_matched", ())),
        anchors_missing=tuple(matched.get("anchors_missing", ())),
        anchors_total=matched.get("anchors_total"),
        citation_marker=marker_fields["citation_marker"],
        citation_markers=marker_fields["citation_markers"],
        negation_pairs=tuple(frames.get("negation_pairs", ())),
        negation_agrees=frames.get("negation_agrees"),
        negation_unresolved_sentences=tuple(frames.get("negation_unresolved_sentences", ())),
        negation_not_assessed_sentences=tuple(frames.get("negation_not_assessed_sentences", ())),
    )


def assess_research_claim_source(
    *,
    assessment_id: str,
    claim_id: str,
    claim_text: str,
    source: SourceObservation,
    source_text: str | None,
    as_of: str,
    evidence_ids: tuple[str, ...] = (),
    stop_words: Iterable[str] = DEFAULT_STOP_WORDS,
    understanding: dict[str, Any] | None = None,
) -> AssessmentEnvelope:
    """Build a universal, hash-sealed assessment envelope for one source link."""
    if source.checked_at is not None:
        from ..schema import parse_timestamp
        if parse_timestamp(source.checked_at, "source.checked_at") > parse_timestamp(as_of, "as_of"):
            raise ValueError("source check is later than assessment as_of; look-ahead is forbidden")

    stop_words = tuple(stop_words)
    if source.outcome in {SourceOutcome.VALID, SourceOutcome.PARTIAL} and not evidence_ids:
        raise ValueError("admitted evidence_ids are required for a source with extracted content")

    match = review_claim_source(
        claim_id=claim_id,
        claim_text=claim_text,
        source=source,
        source_text=source_text,
        stop_words=stop_words,
    )
    profile = get_profile("research.claim_source_review")
    if source.outcome in {SourceOutcome.VALID, SourceOutcome.PARTIAL}:
        run_status = AssessmentRunStatus.COMPLETED if source.outcome == SourceOutcome.VALID else AssessmentRunStatus.INCOMPLETE
    else:
        run_status = AssessmentRunStatus.INSUFFICIENT_INPUT

    source_payload = {
        "claim_id": claim_id,
        "claim_text": claim_text,
        "source": source.to_dict(),
        "source_text_sha256": hashlib.sha256(source_text.encode("utf-8")).hexdigest() if source_text else None,
        "stop_words": sorted({word.casefold() for word in stop_words}),
    }
    result_payload = match.to_dict()
    limitations = (
        "Lexical token coverage is not semantic entailment, factual accuracy, source authority, or calibrated confidence.",
        "A human reviewer must inspect source context, methods, counterevidence, and whether the source logically supports the claim.",
    )
    warnings: tuple[str, ...] = ("source claim support is not decided by lexical matching alone",)
    if understanding is not None:
        from .frozen_understanding import evaluate_frozen_understanding
        if source_text is None:
            raise ValueError("frozen understanding requires available source_text")
        result_payload["understanding"] = evaluate_frozen_understanding(
            understanding, claim_text=claim_text, source_text=source_text,
        )
        source_payload["understanding_sha256"] = sha256_hex(understanding)
        warnings = warnings + (
            "frozen field comparison is deterministic over model-produced representations; "
            "the engine verifies seals and comparison only, not the correctness of the interpretation",
        )
        limitations = limitations + (
            "Frozen understanding artifacts are evidence that can be challenged: a reviewer may reject any field or excerpt.",
        )
    input_sha = sha256_hex(source_payload)
    return seal_assessment(AssessmentEnvelope(
        assessment_id=assessment_id,
        profile_id=profile.profile_id,
        profile_version=profile.version,
        run_status=run_status,
        as_of=as_of,
        input_sha256=input_sha,
        result_payload=result_payload,
        evidence_ids=evidence_ids,
        warnings=warnings,
        limitations=limitations,
    ))
