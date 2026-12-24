"""Deterministic claim decomposition log (no verdict).

Splits a claim sentence at Arabic/English commas/semicolons and at the Arabic
conjunction "و" (space + waw + Arabic letter) into sub-claims, returning each
with its script-neutral anchors. When the boundaries are not unambiguous,
returns status ``unresolved`` (غير محسوم) instead of guessing.
"""

from __future__ import annotations

import re
from typing import Any

# Split at commas/semicolons, and at the Arabic conjunction waw when it is
# attached to a definite noun (و + ال / األ). A waw that is a root letter
# (e.g. واقعي) is not treated as a boundary.
_SPLIT_PATTERN = re.compile(r"(?:[،,;؛]\s+|\s+و(?=(?:ال|ا[أإآ]ل)))")
_ANCHOR_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9-]*|\b\d+(?:-\d+)?\b")
_CITATION_MARKER_RE = re.compile(r"[\u0600-\u06ff]\.(\d{1,2})(?!\d)")


def _strip_citation_marker(text: str) -> str:
    return _CITATION_MARKER_RE.sub(
        lambda m: m.group(0)[:m.start(1) - m.start(0)] + " " * len(m.group(1)),
        text,
    )


def _anchors(text: str) -> list[str]:
    cleaned = _strip_citation_marker(text)
    return sorted(set(_ANCHOR_PATTERN.findall(cleaned)))


def decompose_claim(text: str) -> dict[str, Any]:
    """Split a claim sentence into sub-claims with anchors; no aggregate verdict."""
    if not isinstance(text, str) or not text.strip():
        return {
            "status": "unresolved",
            "status_label": "غير محسوم",
            "reason": "empty_claim",
            "claims": [],
        }
    raw_parts = _SPLIT_PATTERN.split(text.strip())
    parts = [part.strip() for part in raw_parts if part.strip()]
    if len(parts) < 2:
        return {
            "status": "unresolved",
            "status_label": "غير محسوم",
            "reason": "no_unambiguous_boundary",
            "claims": [],
        }
    if any(not any(ch.isalpha() for ch in part) for part in parts):
        return {
            "status": "unresolved",
            "status_label": "غير محسوم",
            "reason": "empty_fragment",
            "claims": [],
        }
    claims: list[dict[str, Any]] = []
    for index, part in enumerate(parts, start=1):
        anchors = _anchors(part)
        claims.append({
            "index": index,
            "text": part,
            "anchors": anchors,
            "anchor_count": len(anchors),
        })
    return {
        "status": "decomposed",
        "claim_count": len(claims),
        "claims": claims,
    }
