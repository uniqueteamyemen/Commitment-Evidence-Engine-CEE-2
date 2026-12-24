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
    for name, value in (
        ("model", model),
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
        "model_version": model_version,
        "instructions": instructions,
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


def _compare_entity(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Any normalized exact/containment or shared-word match between entity lists."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "both representations list no entity values"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"entity missing on one side: claim={claim_values!r}, source={source_values!r}"
    matched: list[str] = []
    for claim_value in claim_values:
        for source_value in source_values:
            left, right = _fold(claim_value), _fold(source_value)
            if left == right:
                matched.append(f"claim entity {claim_value!r} == source entity {source_value!r} (exact, casefold)")
            elif left in right or right in left:
                matched.append(f"claim entity {claim_value!r} is contained in / contains source entity {source_value!r}")
            elif _words(claim_value) & _words(source_value):
                shared = sorted(_words(claim_value) & _words(source_value))
                matched.append(
                    f"claim entity {claim_value!r} shares tokens {shared!r} with source entity {source_value!r}"
                )
    if matched:
        return VERDICT_MATCH, "; ".join(dict.fromkeys(matched))
    return VERDICT_MISMATCH, (
        f"no normalized overlap between claim entities {claim_values!r} and source entities {source_values!r}"
    )


def _compare_relation_direction(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Match when direction, subject word overlap, and object word overlap all agree."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "both representations list no relation/direction"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"relation missing on one side: claim={claim_values!r}, source={source_values!r}"
    claim_directions = sorted({
        _fold(item.get("direction")) for item in claim_values
        if isinstance(item, dict) and _fold(item.get("direction"))
    })
    source_directions = sorted({
        _fold(item.get("direction")) for item in source_values
        if isinstance(item, dict) and _fold(item.get("direction"))
    })
    matched: list[str] = []
    for claim_item in claim_values:
        if not isinstance(claim_item, dict):
            continue
        for source_item in source_values:
            if not isinstance(source_item, dict):
                continue
            c_dir = _fold(claim_item.get("direction"))
            s_dir = _fold(source_item.get("direction"))
            if not c_dir or c_dir != s_dir:
                continue
            subject_shared = _words(claim_item.get("subject")) & _words(source_item.get("subject"))
            object_shared = _words(claim_item.get("object")) & _words(source_item.get("object"))
            if not subject_shared or not object_shared:
                continue
            matched.append(
                f"direction {c_dir!r} == {s_dir!r}; subject overlap {sorted(subject_shared)!r}; "
                f"object overlap {sorted(object_shared)!r}; claim relation {claim_item.get('relation')!r}, "
                f"source relation {source_item.get('relation')!r}"
            )
    if matched:
        return VERDICT_MATCH, "; ".join(dict.fromkeys(matched))
    if claim_directions and source_directions and set(claim_directions) != set(source_directions):
        return VERDICT_MISMATCH, (
            f"direction differs: claim {claim_directions!r} vs source {source_directions!r}"
        )
    return VERDICT_UNRESOLVED, (
        f"no relation pair agreed on direction+subject+object: claim={claim_values!r}, source={source_values!r}"
    )


def _decimal(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value)).normalize()
    except (InvalidOperation, ValueError):
        return None


def _unit(value: Any) -> str:
    folded = _fold(value)
    return "%" if folded in {"%", "٪", "percent"} else folded


def _compare_quantity_unit(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Match when every claim quantity has an equal numeric value + unit in the source."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "both representations list no quantity+unit"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"quantity missing on one side: claim={claim_values!r}, source={source_values!r}"
    matches: list[str] = []
    unmatched: list[Any] = []
    for claim_item in claim_values:
        if not isinstance(claim_item, dict):
            unmatched.append(claim_item)
            continue
        claim_number = _decimal(claim_item.get("value"))
        claim_unit = _unit(claim_item.get("unit"))
        found = False
        for source_item in source_values:
            if not isinstance(source_item, dict):
                continue
            if (
                claim_number is not None
                and claim_number == _decimal(source_item.get("value"))
                and claim_unit == _unit(source_item.get("unit"))
            ):
                matches.append(
                    f"claim {claim_item.get('value')} {claim_item.get('unit')} (qualifier {claim_item.get('qualifier')!r}) "
                    f"== source {source_item.get('value')} {source_item.get('unit')} (qualifier {source_item.get('qualifier')!r})"
                )
                found = True
                break
        if not found:
            unmatched.append(claim_item)
    if matches and not unmatched:
        return VERDICT_MATCH, "; ".join(matches)
    if matches and unmatched:
        return VERDICT_UNRESOLVED, f"only some claim quantities matched: matched={matches!r}; unmatched={unmatched!r}"
    return VERDICT_MISMATCH, (
        f"no claim quantity equals a source quantity: claim={claim_values!r}, source={source_values!r}"
    )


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
    """Scope values match on normalized equality/containment or shared words."""
    if not claim_values and not source_values:
        return VERDICT_NOT_FOUND, "no scope value in either representation"
    if not claim_values or not source_values:
        return VERDICT_NOT_FOUND, f"scope missing on one side: claim={claim_values!r}, source={source_values!r}"
    for claim_value in claim_values:
        for source_value in source_values:
            left, right = _fold(claim_value), _fold(source_value)
            if left == right or left in right or right in left:
                return VERDICT_MATCH, f"claim scope {claim_value!r} == source scope {source_value!r}"
            shared = _words(claim_value) & _words(source_value)
            if shared:
                return VERDICT_MATCH, (
                    f"claim scope {claim_value!r} shares tokens {sorted(shared)!r} with source scope {source_value!r}"
                )
    return VERDICT_MISMATCH, f"scope differs: claim={claim_values!r}, source={source_values!r}"


def _compare_causality(claim_values: list[Any], source_values: list[Any]) -> tuple[str, str]:
    """Compare causality type sets (causal/associational/etc); unknown -> unresolved."""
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
    if claim_types == source_types:
        return VERDICT_MATCH, f"causality type {claim_types!r} == {source_types!r}"
    return VERDICT_MISMATCH, f"causality type claim={claim_types!r} vs source={source_types!r}"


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
            "model_version": claim_artifact["model_version"],
            "instructions": claim_artifact["instructions"],
            "created_at": claim_artifact["created_at"],
            "input_sha256": claim_artifact["input_sha256"],
        },
        "source_artifact": {
            "artifact_sha256": source_artifact["artifact_sha256"],
            "model": source_artifact["model"],
            "model_version": source_artifact["model_version"],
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
