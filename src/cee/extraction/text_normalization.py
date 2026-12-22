"""Deterministic normalization for extracted text, including Arabic visual-to-logical reordering.

Arabic text extracted from many PDFs arrives in *visual* (glyph) order: words are
stored left-to-right while the logical reading is right-to-left. The fix is NFKC
(presentation forms -> base letters) followed by python-bidi reordering back to
logical order.

The visual/logical decision is made by comparing a cheap reversal score *before
and after* bidi reordering: a word whose first letter is a word-final-only letter
(teh marbuta / alef maqsura) is a strong reversal signal. This keys on *order*,
not on the presence of Arabic Presentation Forms, so:
- reversed Arabic written with plain base letters is still corrected;
- logical Arabic (even if it contains presentation forms) is left untouched.
"""

from __future__ import annotations

import re
import unicodedata

_ARABIC_BLOCKS = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)
_ARABIC_WORD_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]+")

# Word-final-only letters that essentially never start an Arabic word.
_FINAL_ONLY = frozenset({0x0629, 0x0649})  # teh marbuta, alef maqsura

# Encoding-substitution artifacts from Urdu/Farsi fonts, applied only when the
# visual-order (font-substitution) path is taken; never to clean logical text.
_ARTIFACT_MAP = {
    0x06CC: 0x064A,  # Farsi Yeh -> Arabic Yeh
    0x06BE: 0x0647,  # Heh Doachashmee -> Arabic Heh
}


def _in_ranges(char: str, ranges: tuple[tuple[int, int], ...]) -> bool:
    code = ord(char)
    return any(lo <= code <= hi for lo, hi in ranges)


def _has_arabic(text: str) -> bool:
    return any(_in_ranges(char, _ARABIC_BLOCKS) for char in text)


def _arabic_words(text: str) -> list[str]:
    return _ARABIC_WORD_RE.findall(text)


def _reversal_score(text: str) -> float:
    """Fraction of Arabic words that START with a word-final-only letter."""
    words = _arabic_words(text)
    if not words:
        return 0.0
    starts_final = sum(1 for word in words if ord(word[0]) in _FINAL_ONLY)
    return starts_final / len(words)


def normalize_extracted_text(text: str) -> tuple[str, str]:
    """Return (normalized_text, mode).

    mode is one of: ``none``, ``nfc``, ``nfc+bidi``, or ``bidi-unavailable``.
    ``bidi-unavailable`` means the text appears to be in visual order but the
    python-bidi dependency could not be imported or failed; the caller must
    surface that limitation instead of treating the text as fully normalized.
    """
    if not isinstance(text, str) or not text:
        return text, "none"
    if not _has_arabic(text):
        nfkc = unicodedata.normalize("NFKC", text)
        return nfkc, ("nfc" if nfkc != text else "none")

    nfkc = unicodedata.normalize("NFKC", text)
    try:
        from bidi import algorithm as bidi_algorithm
    except Exception:
        return nfkc, ("bidi-unavailable" if _reversal_score(nfkc) > 0 else "nfc")

    reordered = bidi_algorithm.get_display(nfkc)
    if _reversal_score(nfkc) > _reversal_score(reordered):
        return reordered.translate(_ARTIFACT_MAP), "nfc+bidi"
    return nfkc, "nfc"
