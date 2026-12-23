"""Deterministic structural content understanding for meaning-aware matching.

Produces a frozen ContentFrame per text side (claim and source) and a structural
match that complements pure lexical overlap. Fully deterministic (no AI): it uses
explicit negation/exception markers, number+unit extraction, years, capitalized
entities, and content tokens. This is the first layer of the two-track design;
an optional frozen LLM normalization may be added later only as a recorded
preprocessing step, never inside the verdict.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

_NEGATION_EN = {
    "not", "never", "no", "without", "lack", "lacks", "lacking", "cannot",
    "can't", "won't", "doesn't", "didn't", "isn't", "aren't", "nor", "none",
    "fail", "fails", "failed",
}
_NEGATION_AR = {"لا", "لم", "لن", "غير", "بدون", "ليس", "ليست", "ما"}
_EXCEPTION_EN = {"except", "unless", "excluding", "other than", "apart from", "save for"}
_EXCEPTION_AR = {"إلا", "باستثناء", "فيما عدا", "عدا", "سوى"}

_STOP = {
    "the", "a", "an", "and", "or", "of", "in", "on", "to", "for", "with",
    "is", "are", "was", "were", "be", "been", "by", "as", "at", "it", "its",
    "this", "that", "these", "those", "from", "their", "our", "your",
    "في", "من", "على", "إلى", "عن", "هذا", "هذه", "ذلك", "أن", "إن", "كان",
    "كانت", "و", "ثم", "أو", "كل", "ما", "بين", "حتى", "قد", "لقد", "التي",
    "الذي", "هو", "هي", "هم",
}

_NUMBER_RE = re.compile(r"(\d{1,3}(?:[,\s]\d{3})*(?:\.\d+)?|\d+)\s*([%٪]|[\u0600-\u06FF]{2,20}|[A-Za-z]{2,20})?")
_YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")
_ENTITY_RE = re.compile(r"\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})*\b")
_TOKEN_RE = re.compile(r"[A-Za-z\u0600-\u06FF0-9%]+")


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?۔؟\n])")


@dataclass(frozen=True)
class ContentFrame:
    text: str
    negation: bool
    negated_sentences: tuple[str, ...]
    exceptions: tuple[str, ...]
    quantities: tuple[tuple[str, str | None], ...]
    years: tuple[str, ...]
    entities: tuple[str, ...]
    core_tokens: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "negation": self.negation,
            "negated_sentences": list(self.negated_sentences),
            "exceptions": list(self.exceptions),
            "quantities": [list(item) for item in self.quantities],
            "years": list(self.years),
            "entities": list(self.entities),
            "core_tokens": list(self.core_tokens),
        }


def _contains_any_word(text: str, markers: set[str]) -> bool:
    # Word-level (token) match, never substring: "economics"/"innovation"/
    # "notably"/"الاقتصاد"/"السلام" must not be treated as negation.
    tokens = set(_TOKEN_RE.findall(text.lower()))
    return bool(tokens & markers)


def _extract_exceptions(text: str) -> tuple[str, ...]:
    found: list[str] = []
    low = text.lower()
    for marker in _EXCEPTION_EN:
        for match in re.finditer(re.escape(marker), low):
            found.append((marker + " " + text[match.end():match.end() + 70]).strip())
    for marker in _EXCEPTION_AR:
        for match in re.finditer(re.escape(marker), text):
            found.append(text[match.start():match.start() + 70].strip())
    return tuple(dict.fromkeys(found))[:10]


def build_content_frame(text: str) -> ContentFrame:
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    low = text.lower()
    # Negation is per-sentence, not one boolean for the whole text: a page may
    # contain one negated sentence among many affirmative ones.
    sentences = [s for s in _SENTENCE_SPLIT.split(text) if s.strip()]
    negated_sentences = tuple(
        s.strip() for s in sentences
        if _contains_any_word(s, _NEGATION_EN) or _contains_any_word(s, _NEGATION_AR)
    )
    negation = bool(negated_sentences)
    exceptions = _extract_exceptions(text)
    quantities = tuple((m.group(1).replace(" ", "").replace(",", ""), m.group(2)) for m in _NUMBER_RE.finditer(text))
    years = tuple(_YEAR_RE.findall(text))
    entities = tuple(sorted(set(_ENTITY_RE.findall(text)))[:20])
    tokens = _TOKEN_RE.findall(low)
    core = tuple(dict.fromkeys(t for t in tokens if t not in _STOP and t not in _NEGATION_EN and t not in _NEGATION_AR))
    return ContentFrame(
        text=text, negation=negation, negated_sentences=negated_sentences,
        exceptions=exceptions, quantities=quantities,
        years=years, entities=entities, core_tokens=core,
    )


def match_frames(claim: ContentFrame, source: ContentFrame) -> dict[str, Any]:
    """Structural match; complements (never replaces) lexical match."""
    claim_core = set(claim.core_tokens)
    source_core = set(source.core_tokens)
    matched = sorted(claim_core & source_core)
    missing = sorted(claim_core - source_core)
    overlap = len(matched) / len(claim_core) if claim_core else 0.0
    quantity_overlap = sorted(set(claim.quantities) & set(source.quantities))
    year_overlap = sorted(set(claim.years) & set(source.years))
    entity_overlap = sorted(set(claim.entities) & set(source.entities))
    source_low = source.text.lower()
    exception_in_source = [
        exc for exc in claim.exceptions
        if any(word in source_low for word in exc.split() if len(word) >= 3)
    ]
    return {
        "core_overlap": round(overlap, 3),
        "matched_tokens": matched[:40],
        "missing_tokens": missing[:40],
        "negation_agrees": claim.negation == source.negation,
        "claim_negated": claim.negation,
        "source_negated": source.negation,
        "quantity_overlap": quantity_overlap,
        "year_overlap": year_overlap,
        "entity_overlap": entity_overlap,
        "exceptions_in_source": exception_in_source,
    }
