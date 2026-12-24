"""Frozen two-side content understanding artifacts and deterministic field comparison.

Each side (claim alone; source alone) is represented by a model in a closed
phase and sealed with SHA-256 + model/version + instructions + time. Artifacts
are immutable after sealing. This module only verifies seals and compares the
frozen representations deterministically: it never calls a model and never emits
an aggregate SUPPORTED/REFUTED verdict. Per field it reports one of
``match | mismatch | not_found | unresolved`` with its basis and supporting text.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import hashlib
import inspect
import re
from typing import Any

from ..schema import canonical_bytes

UNDERSTANDING_CONTRACT = "frozen-understanding/0.1"

UNDERSTANDING_FIELDS = (
    "entity",
    "relation_direction",
    "quantity_unit",
    "time",
    "negation",
    "exception",
    "scope",
    "causality",
)

VERDICT_MATCH = "match"
VERDICT_PARTIAL = "partial"
VERDICT_MISMATCH = "mismatch"
VERDICT_NOT_FOUND = "not_found"
VERDICT_UNRESOLVED = "unresolved"

_WORD_RE = re.compile(r"[a-z0-9]+")


def _sha256(payload: Any) -> str:
    return hashlib.sha256(canonical_bytes(payload)).hexdigest()


def seal_understanding_artifact(
    *,
    kind: str,
    model: str,
    provider_model_label: str | None = None,
    model_version: str,
    instructions: str,
    created_at: str,
    input_sha256: str,
    representation: dict[str, Any],
    supporting_passage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Seal one side's representation: SHA over the body + provenance metadata."""
    if kind not in {"claim", "source"}:
        raise ValueError("understanding kind must be 'claim' or 'source'")
    label = provider_model_label if provider_model_label is not None else model
    for name, value in (
        ("model", model),
        ("provider_model_label", label),
        ("model_version", model_version),
        ("instructions", instructions),
        ("created_at", created_at),
        ("input_sha256", input_sha256),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a non-empty string")
    body: dict[str, Any] = {
        "contract": UNDERSTANDING_CONTRACT,
        "kind": kind,
        "model": model,
        "provider_model_label": label,
        "model_version": model_version,
        "instructions": instructions,
        "prompt_sha256": hashlib.sha256(instructions.encode("utf-8")).hexdigest(),
        "created_at": created_at,
        "input_sha256": input_sha256,
        "representation": representation,
    }
    if supporting_passage is not None:
        body["supporting_passage"] = supporting_passage
    return {**body, "artifact_sha256": _sha256(body)}


def verify_understanding_artifact(
    artifact: Any,
    *,
    kind: str,
    input_sha256: str,
) -> None:
    """Reject a tampered or mismatched artifact (raises ValueError)."""
    if not isinstance(artifact, dict):
        raise ValueError(f"{kind} understanding artifact must be a JSON object")
    body = {key: value for key, value in artifact.items() if key != "artifact_sha256"}
    if artifact.get("contract") != UNDERSTANDING_CONTRACT:
        raise ValueError(f"{kind} understanding contract does not match {UNDERSTANDING_CONTRACT!r}")
    if artifact.get("kind") != kind:
        raise ValueError(f"understanding artifact kind {artifact.get('kind')!r} is not {kind!r}")
    for name in ("model", "model_version", "instructions", "created_at", "input_sha256"):
        value = artifact.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{kind} understanding artifact is missing {name}")
    provider_label = artifact.get("provider_model_label")
    if provider_label is not None and (not isinstance(provider_label, str) or not provider_label.strip()):
        raise ValueError(f"{kind} understanding artifact has an empty provider_model_label")
    prompt_sha = artifact.get("prompt_sha256")
    if prompt_sha is not None and prompt_sha != hashlib.sha256(
        artifact["instructions"].encode("utf-8")
    ).hexdigest():
        raise ValueError(f"{kind} understanding prompt_sha256 does not match its instructions")
    if artifact.get("input_sha256") != input_sha256:
        raise ValueError(
            f"{kind} understanding input_sha256 does not match the supplied {kind} text"
        )
    if artifact.get("artifact_sha256") != _sha256(body):
        raise ValueError(f"{kind} understanding artifact SHA-256 does not match its sealed content")
    representation = artifact.get("representation")
    if not isinstance(representation, dict):
        raise ValueError(f"{kind} understanding representation must be a JSON object")
    missing = [field for field in UNDERSTANDING_FIELDS if field not in representation]
    if missing:
        raise ValueError(f"{kind} understanding representation is missing fields: {missing}")


def _values(representation: dict[str, Any], field: str) -> list[Any]:
    entry = representation.get(field)
    if isinstance(entry, dict):
        values = entry.get("values")
        return list(values) if isinstance(values, list) else []
    if isinstance(entry, list):
        return list(entry)
    return []


def _fold(value: Any) -> str:
    return " ".join(str(value).casefold().split())


def _words(value: Any) -> set[str]:
    return set(_WORD_RE.findall(_fold(value)))


_ENTITY_RANK = {"none": 0, "unresolved": 1, "partial": 2, "full": 3}


def _phrase_match_status(claim_phrase: Any, source_phrase: Any) -> tuple[str, float, list[str], list[str]]:
    """How completely one source phrase covers one claim phrase.

    Returns (status, coverage, shared, missing):
      full       - normalized equality, or every claim word is in the source phrase;
      partial    - >=2 shared content words but not all claim words;
      unresolved - only one shared word (e.g. 'ach') without covering the phrase;
      none       - no shared word.
    """
    claim_text = _fold(claim_phrase)
    source_text = _fold(source_phrase)
    if not claim_text or not source_text:
        return "none", 0.0, [], []
    claim_words = _words(claim_phrase)
    source_words = _words(source_phrase)
    if not claim_words:
        if claim_text in source_text:
            return "full", 1.0, [], []
        return "none", 0.0, [], []
    if claim_text == source_text or claim_words <= source_words:
        return "full", 1.0, sorted(claim_words), []
    shared = sorted(claim_words & source_words)
    missing = sorted(claim_words - source_words)
    if not shared:
        return "none", 0.0, [], missing
    coverage = len(shared) / len(claim_words)
    if len(shared) == 1:
        return "unresolved", coverage, shared, missing
    return "partial", coverage, shared, missing


def _compare_entity(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Grade every claim entity against source entities: full, partial, or unresolved."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "both representations list no entity values"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"entity missing on one side: claim={claim_values!r}, source={source_values!r}"
    statuses: list[str] = []
    basis_parts: list[str] = []
    for claim_value in claim_values:
        best = ("none", 0.0, [], [], None)
        for source_value in source_values:
            status, coverage, shared, missing = _phrase_match_status(claim_value, source_value)
            if (_ENTITY_RANK[status], coverage) > (_ENTITY_RANK[best[0]], best[1]):
                best = (status, coverage, shared, missing, source_value)
        status, coverage, shared, missing, source_value = best
        statuses.append(status)
        if status == "full":
            why = "exact" if _fold(claim_value) == _fold(source_value) else "all claim words contained in source"
            basis_parts.append(
                f"claim entity {claim_value!r} -> full ({why}) vs source entity {source_value!r}; coverage 1.00"
            )
        else:
            basis_parts.append(
                f"claim entity {claim_value!r} -> {status} vs best source entity {source_value!r}; "
                f"coverage {coverage:.2f}; shared {shared!r}; missing {missing!r}"
            )
    if all(status == "full" for status in statuses):
        return VERDICT_MATCH, "; ".join(basis_parts)
    if any(status in {"full", "partial"} for status in statuses):
        return VERDICT_PARTIAL, "; ".join(basis_parts)
    if any(status == "unresolved" for status in statuses):
        return VERDICT_UNRESOLVED, "; ".join(basis_parts)
    return VERDICT_MISMATCH, "; ".join(basis_parts)


def _compare_relation_direction(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Direction must agree; claim subject+object words must be covered by source for match."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "both representations list no relation/direction"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"relation missing on one side: claim={claim_values!r}, source={source_values!r}"
    candidates: list[tuple[str, float, str]] = []
    for claim_item in claim_values:
        if not isinstance(claim_item, dict):
            continue
        c_dir = _fold(claim_item.get("direction"))
        for source_item in source_values:
            if not isinstance(source_item, dict):
                continue
            s_dir = _fold(source_item.get("direction"))
            if not c_dir or not s_dir:
                continue
            if c_dir != s_dir:
                candidates.append((
                    "mismatch", 0.0, f"direction differs: claim {c_dir!r} vs source {s_dir!r}",
                ))
                continue
            claim_words = _words(claim_item.get("subject")) | _words(claim_item.get("object"))
            source_words = _words(source_item.get("subject")) | _words(source_item.get("object"))
            if not claim_words:
                candidates.append(("unresolved", 0.0, "claim relation has no subject/object words to compare"))
                continue
            shared = sorted(claim_words & source_words)
            missing = sorted(claim_words - source_words)
            coverage = len(shared) / len(claim_words)
            if shared and coverage == 1.0:
                status = "match"
            elif len(shared) >= 2:
                status = "partial"
            elif len(shared) == 1:
                status = "unresolved"
            else:
                status = "unresolved"
            candidates.append((
                status,
                coverage,
                f"direction {c_dir!r} == {s_dir!r}; subject+object word coverage "
                f"{len(shared)}/{len(claim_words)}={coverage:.2f}; shared {shared!r}; missing {missing!r}; "
                f"claim relation {claim_item.get('relation')!r}, source relation {source_item.get('relation')!r}",
            ))
    if not candidates:
        return VERDICT_UNRESOLVED, (
            f"no comparable relation pair: claim={claim_values!r}, source={source_values!r}"
        )
    rank = {"match": 4, "partial": 3, "unresolved": 2, "mismatch": 1}
    best_status = max(candidates, key=lambda item: (rank[item[0]], item[1]))[0]
    details = [detail for status, _coverage, detail in candidates if status == best_status]
    verdict = {
        "match": VERDICT_MATCH,
        "partial": VERDICT_PARTIAL,
        "unresolved": VERDICT_UNRESOLVED,
        "mismatch": VERDICT_MISMATCH,
    }[best_status]
    return verdict, "; ".join(dict.fromkeys(details))


def _decimal(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value)).normalize()
    except (InvalidOperation, ValueError):
        return None


def _unit(value: Any) -> str:
    folded = _fold(value)
    return "%" if folded in {"%", "٪", "percent"} else folded


_QUALIFIER_GROUPS = {
    "upper_bound": ("up to", "at most", "as much as", "no more than", "maximum", "max"),
    "lower_bound": ("at least", "minimum", "min", "no less than"),
    "approximate": ("about", "approximately", "around", "roughly"),
    "exact": ("exactly", "exact"),
}


def _qualifier_class(value: Any) -> str | None:
    if value is None:
        return None
    text = _fold(value)
    if text in {"", "none", "null"}:
        return None
    for name, phrases in _QUALIFIER_GROUPS.items():
        if text in phrases:
            return name
    return f"other:{text}"


def _compare_quantity_unit(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Equal numeric value+unit, then compare qualifiers (match/partial/unresolved)."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "both representations list no quantity+unit"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"quantity missing on one side: claim={claim_values!r}, source={source_values!r}"
    statuses: list[str] = []
    basis_parts: list[str] = []
    unmatched: list[Any] = []
    for claim_item in claim_values:
        if not isinstance(claim_item, dict):
            unmatched.append(claim_item)
            continue
        claim_number = _decimal(claim_item.get("value"))
        claim_unit = _unit(claim_item.get("unit"))
        matched_source = None
        for source_item in source_values:
            if not isinstance(source_item, dict):
                continue
            if (
                claim_number is not None
                and claim_number == _decimal(source_item.get("value"))
                and claim_unit == _unit(source_item.get("unit"))
            ):
                matched_source = source_item
                break
        if matched_source is None:
            unmatched.append(claim_item)
            continue
        claim_qualifier = claim_item.get("qualifier")
        source_qualifier = matched_source.get("qualifier")
        claim_qualifier_text = _fold(claim_qualifier) if claim_qualifier is not None else ""
        source_qualifier_text = _fold(source_qualifier) if source_qualifier is not None else ""
        claim_class = _qualifier_class(claim_qualifier)
        source_class = _qualifier_class(source_qualifier)
        base = (
            f"claim {claim_item.get('value')} {claim_item.get('unit')} (qualifier {claim_qualifier!r}) vs "
            f"source {matched_source.get('value')} {matched_source.get('unit')} (qualifier {source_qualifier!r})"
        )
        if claim_class is None or source_class is None:
            statuses.append("unresolved")
            basis_parts.append(f"{base}: measure matches but qualifier missing on one side -> unresolved")
        elif claim_qualifier_text == source_qualifier_text:
            statuses.append("match")
            basis_parts.append(f"{base}: qualifier equal")
        elif claim_class == source_class:
            statuses.append("match")
            basis_parts.append(
                f"{base}: measure matches; qualifiers semantically compatible ({claim_class}); caveat: wording differs"
            )
        else:
            statuses.append("partial")
            basis_parts.append(
                f"{base}: measure matches but qualifier differs ({claim_class} vs {source_class}) -> partial"
            )
    if not statuses and unmatched:
        return VERDICT_MISMATCH, (
            f"no claim quantity equals a source quantity: claim={claim_values!r}, source={source_values!r}"
        )
    rank = {"match": 4, "partial": 3, "unresolved": 2}
    worst = min(statuses, key=lambda status: rank[status])
    if unmatched:
        unmatched_text = "unmatched claim quantities: " + repr(unmatched)
        if worst == "match":
            worst = "partial"
        basis_parts.append(unmatched_text)
    verdict = {"match": VERDICT_MATCH, "partial": VERDICT_PARTIAL, "unresolved": VERDICT_UNRESOLVED}[worst]
    return verdict, "; ".join(basis_parts)


def _compare_time(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Time values match on normalized equality/containment; both-empty is not_found."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "no time value in either representation"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"time missing on one side: claim={claim_values!r}, source={source_values!r}"
    for claim_value in claim_values:
        for source_value in source_values:
            left, right = _fold(claim_value), _fold(source_value)
            if left == right or left in right or right in left:
                return VERDICT_MATCH, f"claim time {claim_value!r} == source time {source_value!r}"
    return VERDICT_MISMATCH, f"time differs: claim={claim_values!r}, source={source_values!r}"


def _compare_negation(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Match/mismatch sentence polarity; not_assessed/unresolved/missing -> unresolved."""
    claim_polarity = [
        _fold(item.get("polarity")) for item in claim_values if isinstance(item, dict)
    ]
    source_polarity = [
        _fold(item.get("polarity")) for item in source_values if isinstance(item, dict)
    ]
    markers = [
        item.get("marker") for item in claim_values
        if isinstance(item, dict) and item.get("marker")
    ]
    marker_text = f" (claim marker {markers!r})" if markers else ""
    unknown = {"", "not_assessed", "unresolved"}
    if (
        not claim_polarity
        or not source_polarity
        or any(polarity in unknown for polarity in claim_polarity)
        or any(polarity in unknown for polarity in source_polarity)
    ):
        return VERDICT_UNRESOLVED, (
            f"claim polarity {claim_polarity!r}{marker_text}, source polarity {source_polarity!r}; "
            "not_assessed/unresolved/missing polarity cannot be compared"
        )
    if set(claim_polarity) == set(source_polarity):
        return VERDICT_MATCH, (
            f"claim polarity {claim_polarity!r} == source polarity {source_polarity!r}{marker_text}"
        )
    return VERDICT_MISMATCH, (
        f"claim polarity {claim_polarity!r} != source polarity {source_polarity!r}{marker_text}"
    )


def _compare_exception(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Exceptions match on normalized equality/containment or shared words."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "no exception value in either representation"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"exception missing on one side: claim={claim_values!r}, source={source_values!r}"
    for claim_value in claim_values:
        for source_value in source_values:
            left, right = _fold(claim_value), _fold(source_value)
            if left == right or left in right or right in left or (_words(left) & _words(right)):
                return VERDICT_MATCH, f"claim exception {claim_value!r} == source exception {source_value!r}"
    return VERDICT_MISMATCH, f"exception differs: claim={claim_values!r}, source={source_values!r}"


def _compare_scope(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Grade each claim scope against source scopes: full, partial, or unresolved."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "no scope value in either representation"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"scope missing on one side: claim={claim_values!r}, source={source_values!r}"
    statuses: list[str] = []
    basis_parts: list[str] = []
    for claim_value in claim_values:
        best = ("none", 0.0, [], [], None)
        for source_value in source_values:
            status, coverage, shared, missing = _phrase_match_status(claim_value, source_value)
            if (_ENTITY_RANK[status], coverage) > (_ENTITY_RANK[best[0]], best[1]):
                best = (status, coverage, shared, missing, source_value)
        status, coverage, shared, missing, source_value = best
        statuses.append(status)
        basis_parts.append(
            f"claim scope {claim_value!r} -> {status} vs source scope {source_value!r}; "
            f"coverage {coverage:.2f}; shared {shared!r}; missing {missing!r}"
        )
    if all(status == "full" for status in statuses):
        return VERDICT_MATCH, "; ".join(basis_parts)
    if any(status in {"full", "partial"} for status in statuses):
        return VERDICT_PARTIAL, "; ".join(basis_parts)
    if any(status == "unresolved" for status in statuses):
        return VERDICT_UNRESOLVED, "; ".join(basis_parts)
    return VERDICT_MISMATCH, "; ".join(basis_parts)


_MECH_STOP = frozenset({
    "the", "a", "an", "and", "or", "of", "in", "on", "to", "for", "with", "by",
    "before", "after", "through", "via", "that", "this", "those", "these",
    "their", "its", "it", "at", "as", "from", "is", "are", "was", "were", "be",
    "been", "being", "into", "over", "under", "while", "when", "which", "who",
    "whom", "whose", "not", "no", "but", "if", "then", "than", "so", "such",
    "في", "من", "على", "إلى", "عن", "أن", "إن", "و", "ثم", "أو", "كل", "ما",
    "بين", "حتى", "قد", "عبر", "قبل", "بعد", "خلال", "عند", "لدى", "هذه", "هذا",
    "التي", "الذي",
})


def _mechanism_words(value: Any) -> set[str]:
    return {word for word in _words(value) if word not in _MECH_STOP}


def _compare_causality(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Type must agree; mechanism is graded by content-word overlap (not auto-match)."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "no causality value in either representation"
    claim_types = sorted({
        _fold(item.get("type")) for item in claim_values
        if isinstance(item, dict) and _fold(item.get("type"))
    })
    source_types = sorted({
        _fold(item.get("type")) for item in source_values
        if isinstance(item, dict) and _fold(item.get("type"))
    })
    if not claim_types or not source_types:
        return VERDICT_UNRESOLVED, (
            f"causality type missing on one side: claim={claim_types!r}, source={source_types!r}"
        )
    if claim_types != source_types:
        return VERDICT_MISMATCH, f"causality type claim={claim_types!r} vs source={source_types!r}"
    claim_mechanisms = [
        str(item.get("mechanism")) for item in claim_values
        if isinstance(item, dict) and item.get("mechanism") not in (None, "")
    ]
    source_mechanisms = [
        str(item.get("mechanism")) for item in source_values
        if isinstance(item, dict) and item.get("mechanism") not in (None, "")
    ]
    if not claim_mechanisms or not source_mechanisms:
        return VERDICT_UNRESOLVED, (
            f"causality type matches {claim_types!r} but mechanism missing on at least one side "
            f"(claim={claim_mechanisms!r}, source={source_mechanisms!r})"
        )
    best: tuple[str, float, str] | None = None
    rank = {"match": 3, "partial": 2, "unresolved": 1}
    for claim_mechanism in claim_mechanisms:
        claim_words = _mechanism_words(claim_mechanism)
        for source_mechanism in source_mechanisms:
            source_words = _mechanism_words(source_mechanism)
            shared = sorted(claim_words & source_words)
            missing = sorted(claim_words - source_words)
            coverage = len(shared) / len(claim_words) if claim_words else 0.0
            if shared and coverage == 1.0:
                status = "match"
            elif shared:
                status = "partial"
            else:
                status = "unresolved"
            detail = (
                f"type {claim_types!r} == {source_types!r}; mechanism content-word coverage "
                f"{len(shared)}/{len(claim_words)}={coverage:.2f}; shared {shared!r}; missing {missing!r}; "
                f"claim mechanism {claim_mechanism!r}; source mechanism {source_mechanism!r}"
            )
            if best is None or (rank[status], coverage) > (rank[best[0]], best[1]):
                best = (status, coverage, detail)
    assert best is not None
    status, _coverage, detail = best
    verdict = {"match": VERDICT_MATCH, "partial": VERDICT_PARTIAL, "unresolved": VERDICT_UNRESOLVED}[status]
    return verdict, detail


_COMPARATORS = {
    "entity": _compare_entity,
    "relation_direction": _compare_relation_direction,
    "quantity_unit": _compare_quantity_unit,
    "time": _compare_time,
    "negation": _compare_negation,
    "exception": _compare_exception,
    "scope": _compare_scope,
    "causality": _compare_causality,
}


def _code_ref(function: Any) -> str:
    try:
        line = inspect.getsourcelines(function)[1]
    except (OSError, TypeError):
        line = 0
    return f"src/cee/profiles/frozen_understanding.py:{function.__name__}:{line}"


def verify_understanding_pair(
    understanding: Any,
    *,
    claim_text: str,
    source_text: str,
) -> None:
    """Verify both frozen artifacts against the exact claim/source texts."""
    if not isinstance(understanding, dict):
        raise ValueError("understanding must be a JSON object with claim and source artifacts")
    claim_artifact = understanding.get("claim")
    source_artifact = understanding.get("source")
    if claim_artifact is None or source_artifact is None:
        raise ValueError("understanding requires both claim and source artifacts")
    verify_understanding_artifact(
        claim_artifact,
        kind="claim",
        input_sha256=hashlib.sha256(claim_text.encode("utf-8")).hexdigest(),
    )
    verify_understanding_artifact(
        source_artifact,
        kind="source",
        input_sha256=hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
    )


def evaluate_frozen_understanding(
    understanding: dict[str, Any],
    *,
    claim_text: str,
    source_text: str,
) -> dict[str, Any]:
    """Verify the two frozen artifacts and compare their fields deterministically."""
    if not isinstance(understanding, dict):
        raise ValueError("understanding must be a JSON object with claim and source artifacts")
    claim_artifact = understanding.get("claim")
    source_artifact = understanding.get("source")
    claim_input_sha = hashlib.sha256(claim_text.encode("utf-8")).hexdigest()
    source_input_sha = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    verify_understanding_artifact(claim_artifact, kind="claim", input_sha256=claim_input_sha)
    verify_understanding_artifact(source_artifact, kind="source", input_sha256=source_input_sha)

    claim_representation = claim_artifact["representation"]
    source_representation = source_artifact["representation"]
    claim_passage = claim_artifact.get("supporting_passage") or {}
    source_passage = source_artifact.get("supporting_passage") or {}
    claim_excerpt = claim_passage.get("text") or claim_text
    source_excerpt = source_passage.get("text") or source_text

    field_comparisons: list[dict[str, Any]] = []
    for field in UNDERSTANDING_FIELDS:
        comparator = _COMPARATORS[field]
        claim_values = _values(claim_representation, field)
        source_values = _values(source_representation, field)
        verdict, basis = comparator(claim_values, source_values)
        field_comparisons.append({
            "field": field,
            "verdict": verdict,
            "claim_value": claim_values,
            "source_value": source_values,
            "basis": basis,
            "claim_excerpt": claim_excerpt,
            "source_excerpt": source_excerpt,
            "rule": (comparator.__doc__ or "").strip(),
            "code_ref": _code_ref(comparator),
        })

    return {
        "contract": UNDERSTANDING_CONTRACT,
        "claim_artifact": {
            "artifact_sha256": claim_artifact["artifact_sha256"],
            "model": claim_artifact["model"],
            "provider_model_label": claim_artifact.get("provider_model_label"),
            "model_version": claim_artifact["model_version"],
            "prompt_sha256": claim_artifact.get("prompt_sha256"),
            "instructions": claim_artifact["instructions"],
            "created_at": claim_artifact["created_at"],
            "input_sha256": claim_artifact["input_sha256"],
        },
        "source_artifact": {
            "artifact_sha256": source_artifact["artifact_sha256"],
            "model": source_artifact["model"],
            "provider_model_label": source_artifact.get("provider_model_label"),
            "model_version": source_artifact["model_version"],
            "prompt_sha256": source_artifact.get("prompt_sha256"),
            "instructions": source_artifact["instructions"],
            "created_at": source_artifact["created_at"],
            "input_sha256": source_artifact["input_sha256"],
        },
        "claim_representation": claim_representation,
        "source_representation": source_representation,
        "claim_excerpt": claim_excerpt,
        "source_excerpt": source_excerpt,
        "field_comparisons": field_comparisons,
        "assessment_boundary": "field_comparison_only_not_entailment",
    }
