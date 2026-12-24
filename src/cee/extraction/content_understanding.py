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
# "غير" is an idiomatic lexical negator inside a phrase (غير المصرح بها =
# unauthorized), not sentence-polarity negation; it is tracked separately.
_NEGATION_AR = {"لا", "لم", "لن", "بدون", "ليس", "ليست", "ما"}
_AR_LEXICAL_NEGATION = "غير"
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
    negation_not_assessed_sentences: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "negation": self.negation,
            "negated_sentences": list(self.negated_sentences),
            "negation_not_assessed_sentences": list(self.negation_not_assessed_sentences),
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
    # contain one negated sentence among many affirmative ones. Sentences with
    # idiomatic «غير + noun/adjective» are marked not-assessed instead of
    # polarity-negated.
    sentence_frames = _sentence_frames(text)
    negated_sentences = tuple(f["text"] for f in sentence_frames if f["negated"] is True)
    not_assessed = tuple(f["text"] for f in sentence_frames if not f["negation_assessed"])
    negation = bool(negated_sentences)
    exceptions = _extract_exceptions(text)
    quantities = tuple((m.group(1).replace(" ", "").replace(",", ""), m.group(2)) for m in _NUMBER_RE.finditer(text))
    years = tuple(_YEAR_RE.findall(text))
    entities = tuple(sorted(set(_ENTITY_RE.findall(text)))[:20])
    tokens = _TOKEN_RE.findall(low)
    core = tuple(dict.fromkeys(t for t in tokens if t not in _STOP and t not in _NEGATION_EN and t not in _NEGATION_AR))
    return ContentFrame(
        text=text, negation=negation, negated_sentences=negated_sentences,
        negation_not_assessed_sentences=not_assessed,
        exceptions=exceptions, quantities=quantities,
        years=years, entities=entities, core_tokens=core,
    )


NEGATION_MIN_SHARED_TOKENS = 2


def _sentence_frames(text: str) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    for sentence in _SENTENCE_SPLIT.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        token_list = _TOKEN_RE.findall(sentence.lower())
        tokens = frozenset(
            token for token in token_list
            if token not in _STOP and token not in _NEGATION_EN and token not in _NEGATION_AR
        )
        polarity_negated = (
            _contains_any_word(sentence, _NEGATION_EN)
            or _contains_any_word(sentence, _NEGATION_AR)
        )
        lexical_non = _AR_LEXICAL_NEGATION in token_list
        if polarity_negated:
            negated: bool | None = True
            assessed = True
        elif lexical_non:
            # «غير + صفة/اسم» (e.g. غير المصرح بها = unauthorized) is an
            # idiomatic lexical negator inside the phrase, not sentence polarity.
            negated = None
            assessed = False
        else:
            negated = False
            assessed = True
        frames.append({
            "text": sentence,
            "tokens": tokens,
            "negated": negated,
            "negation_assessed": assessed,
        })
    return frames


def match_frames(claim: ContentFrame, source: ContentFrame) -> dict[str, Any]:
    """Structural match; complements (never replaces) lexical match.

    Negation is compared only between matched sentence pairs, never as one
    whole-text boolean. A sentence pair needs at least NEGATION_MIN_SHARED_TOKENS
    shared tokens; low-overlap pairs, unmatched negated claim sentences, and
    sentences with idiomatic «غير» negation leave negation_agrees unresolved
    (None) rather than producing a false result.
    """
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

    claim_sentences = _sentence_frames(claim.text)
    source_sentences = _sentence_frames(source.text)
    negation_pairs: list[dict[str, Any]] = []
    unmatched_negated: list[str] = []
    not_assessed: list[str] = []
    for claim_sentence in claim_sentences:
        tokens = claim_sentence["tokens"]
        if not tokens:
            if claim_sentence["negated"] is True:
                unmatched_negated.append(claim_sentence["text"])
            elif not claim_sentence["negation_assessed"]:
                not_assessed.append(claim_sentence["text"])
            continue
        best = None
        best_overlap = 0
        for source_sentence in source_sentences:
            common = len(tokens & source_sentence["tokens"])
            if common > best_overlap:
                best_overlap = common
                best = source_sentence
        if best is None or best_overlap < NEGATION_MIN_SHARED_TOKENS:
            if claim_sentence["negated"] is True:
                unmatched_negated.append(claim_sentence["text"])
            elif not claim_sentence["negation_assessed"]:
                not_assessed.append(claim_sentence["text"])
            continue
        if not claim_sentence["negation_assessed"] or not best["negation_assessed"]:
            not_assessed.append(claim_sentence["text"])
            continue
        negation_pairs.append({
            "claim_sentence": claim_sentence["text"],
            "source_sentence": best["text"],
            "shared_tokens": best_overlap,
            "claim_negated": claim_sentence["negated"],
            "source_negated": best["negated"],
            "agrees": claim_sentence["negated"] == best["negated"],
        })

    if unmatched_negated or not_assessed or not negation_pairs:
        negation_agrees = None
    else:
        negation_agrees = all(pair["agrees"] for pair in negation_pairs)

    return {
        "core_overlap": round(overlap, 3),
        "matched_tokens": matched[:40],
        "missing_tokens": missing[:40],
        "negation_agrees": negation_agrees,
        "negation_pairs": negation_pairs[:10],
        "negation_unresolved_sentences": unmatched_negated[:10],
        "negation_not_assessed_sentences": not_assessed[:10],
        "claim_negated": claim.negation,
        "source_negated": source.negation,
        "quantity_overlap": quantity_overlap,
        "year_overlap": year_overlap,
        "entity_overlap": entity_overlap,
        "exceptions_in_source": exception_in_source,
    }
