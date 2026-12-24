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

# A leading comma (",13.") can be glued to the previous entry's trailing URL
# wrap; allow it so the glued entry number still starts a new reference.
_ENTRY_START = re.compile(r"(?m)^\s*,?(\d{1,3})\.\s+")
_URL_START = re.compile(r"https?://")

# Conservative reference-section headings; the parser only runs after one of
# these, so a document without such a heading yields zero references.
_REFERENCE_HEADINGS = frozenset({
    "references",
    "works cited",
    "bibliography",
    "references cited",
    "list of references",
    "المراجع",
    "قائمة المراجع",
    "قائمة المصادر",
    "المصادر",
    "المراجع والمصادر",
    "المصادر والمراجع",
    "قائمة المصادر والمراجع",
})


def _normalize_heading(line: str) -> str:
    norm = line.strip().lower()
    norm = norm.rstrip(":.، ")
    norm = re.sub(r"^\s*\d{1,3}\s*[.\-:]\s*", "", norm)
    return norm.strip()


def _extract_url(body: str) -> str | None:
    match = _URL_START.search(body)
    if not match:
        return None
    tail = body[match.start():]
    # A URL never contains a space/tab, and a blank line is a hard boundary.
    # A single newline continues the URL (a line-wrap) unless the next line
    # contains a space (a prose note), or starts a new numbered/Arabic entry.
    # This re-joins URLs wrapped with either lowercase or uppercase letters,
    # while still stopping before a trailing note like "Note after url".
    boundary = re.search(
        r"[ \t]|\r?\n\s*\r?\n|\r?\n(?=[^\r\n]*[ \t])|\r?\n(?=[0-9\u0600-\u06FF(])|,(?=\d)",
        tail,
    )
    if boundary:
        tail = tail[:boundary.start()]
    url = re.sub(r"\r?\n", "", tail)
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


def find_reference_section(text: str) -> str | None:
    """Return the text after the first reference-section heading, or ``None``.

    Conservative: only an exact (case-insensitive) heading line starts the
    section. If no heading is found, returns ``None`` so the caller does not
    parse the whole document.
    """
    if not isinstance(text, str):
        return None
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if _normalize_heading(line) in _REFERENCE_HEADINGS:
            return "\n".join(lines[index + 1:]).strip()
    return None


def extract_reference_entries(text: str) -> list[dict[str, Any]]:
    """Detect the reference section and parse only it; empty without a heading."""
    section = find_reference_section(text)
    if section is None:
        return []
    return parse_reference_list(section)


def extract_reference_entries_from_segments(segments: list[Any]) -> list[dict[str, Any]]:
    """Join text-bearing segments in order and extract the reference section."""
    parts: list[str] = []
    for segment in segments:
        value = getattr(segment, "value", segment)
        if isinstance(value, str) and value.strip():
            parts.append(value)
    return extract_reference_entries("\n".join(parts))


# In-text numeric citation marker: an Arabic letter, then a period, then 1-2
# digits not followed by another digit (e.g. "التعقيد.1", "الموزعة.13").
# This excludes decimals like "1.05" and standalone numbers like "73".
_INLINE_CITE = re.compile(r"[\u0600-\u06FF]\.(\d{1,2})(?!\d)")


def extract_inline_citations(body_text: str, reference_entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Link each in-text numeric marker (word.N) to its reference entry."""
    if not isinstance(body_text, str):
        return []
    by_number = {entry["number"]: entry for entry in reference_entries}
    citations: list[dict[str, Any]] = []
    for match in _INLINE_CITE.finditer(body_text):
        number = int(match.group(1))
        citations.append({
            "number": number,
            "char_offset": match.start(1),
            "linked": number in by_number,
            "reference": by_number.get(number),
        })
    return citations


def link_sentence_citations(
    sentences: list[Any], reference_entries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Automatically link each sentence's inline marker to its reference entry/URL.

    ``sentences`` may be plain strings or objects with a ``value`` attribute
    (e.g. pdf_page_sentence segments). Returns one link per marker found, with
    the sentence index, marker number and the linked reference title/url/status.
    """
    links: list[dict[str, Any]] = []
    for index, sentence in enumerate(sentences):
        value = getattr(sentence, "value", sentence)
        if not isinstance(value, str) or not value.strip():
            continue
        for citation in extract_inline_citations(value, reference_entries):
            reference = citation.get("reference") or {}
            links.append({
                "sentence_index": index,
                "sentence": value,
                "number": citation["number"],
                "char_offset": citation["char_offset"],
                "linked": citation["linked"],
                "title": reference.get("title"),
                "url": reference.get("url"),
                "status": reference.get("status"),
            })
    return links
