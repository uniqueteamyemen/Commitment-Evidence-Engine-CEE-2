"""Deterministic parser for a numbered reference list (e.g. a "Works cited" page).

Operates on line structure, not on annotation bounding boxes: each entry begins
with ``N.`` and continues to the next ``N.`` (or the end). URLs are recovered by
removing whitespace from the trailing URL run, which re-joins URLs wrapped across
lines while preserving real hyphens. An entry with no URL is marked ``no_url``,
not ``ambiguous``, because the absence of a URL is a definite fact.
"""

from __future__ import annotations

import re
from typing import Any

_ENTRY_START = re.compile(r"(?m)^\s*(\d{1,3})\.\s+")
_URL_START = re.compile(r"https?://")


def _extract_url(body: str) -> str | None:
    match = _URL_START.search(body)
    if not match:
        return None
    # URLs contain no whitespace; a line-wrap inserts whitespace inside the URL.
    url = re.sub(r"\s+", "", body[match.start():])
    url = url.rstrip(".,;)\"']>")
    return url or None


def _extract_title(body: str) -> str:
    cutoff = len(body)
    for marker in ("accessed", "https://", "http://", "doi:", "DOI:"):
        index = body.find(marker)
        if index != -1:
            cutoff = min(cutoff, index)
    title = body[:cutoff]
    title = re.sub(r"\s+", " ", title).strip()
    return title.rstrip(" ,.;-")


def parse_reference_list(text: str) -> list[dict[str, Any]]:
    """Parse a numbered reference list into ``[{number, title, url, status}]``."""
    if not isinstance(text, str) or not text.strip():
        return []
    entries: list[dict[str, Any]] = []
    matches = list(_ENTRY_START.finditer(text))
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        url = _extract_url(body)
        title = _extract_title(body)
        entries.append({
            "number": int(match.group(1)),
            "title": title,
            "url": url,
            "status": "ok" if url else "no_url",
        })
    return entries
