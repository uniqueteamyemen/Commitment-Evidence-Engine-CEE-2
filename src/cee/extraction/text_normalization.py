"""Deterministic normalization for extracted text, including Arabic visual-to-logical reordering.

Arabic text extracted from many PDFs arrives in *visual* (glyph) order with
Arabic Presentation Forms. The fix is NFKC (presentation forms -> base letters)
followed by python-bidi reordering back to logical order. A presentation-form
detector gates the reorder so logical-order or non-Arabic text is left intact.
"""

from __future__ import annotations

import unicodedata

_ARABIC_BLOCKS = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)
_PRESENTATION_BLOCKS = ((0xFB50, 0xFDFF), (0xFE70, 0xFEFF))

# Encoding-substitution artifacts from Urdu/Farsi fonts: map to Arabic letters.
# These codepoints are not standard Arabic; their presence signals a font swap.
_ARTIFACT_MAP = {
    0x06CC: 0x064A,  # Farsi Yeh -> Arabic Yeh
    0x06BE: 0x0647,  # Heh Doachashmee -> Arabic Heh
}


def _in_ranges(char: str, ranges: tuple[tuple[int, int], ...]) -> bool:
    code = ord(char)
    return any(lo <= code <= hi for lo, hi in ranges)


def _has_arabic(text: str) -> bool:
    return any(_in_ranges(char, _ARABIC_BLOCKS) for char in text)


def _has_presentation_forms(text: str) -> bool:
    return any(_in_ranges(char, _PRESENTATION_BLOCKS) for char in text)


def normalize_extracted_text(text: str) -> tuple[str, str]:
    """Return (normalized_text, mode) where mode is ``none``, ``nfc``, or ``nfc+bidi``."""
    if not isinstance(text, str) or not text:
        return text, "none"
    if not _has_arabic(text):
        nfkc = unicodedata.normalize("NFKC", text)
        return nfkc, ("nfc" if nfkc != text else "none")

    nfkc = unicodedata.normalize("NFKC", text)
    nfkc = nfkc.translate(_ARTIFACT_MAP)

    # Presentation forms signal visual (glyph) order: reorder to logical.
    if _has_presentation_forms(text):
        try:
            from bidi import algorithm as bidi_algorithm

            logical = bidi_algorithm.get_display(nfkc)
            return logical, "nfc+bidi"
        except Exception:
            return nfkc, "nfc"
    return nfkc, "nfc"
