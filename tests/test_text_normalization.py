"""Unit tests for deterministic extracted-text normalization (Arabic visual-to-logical)."""

from __future__ import annotations

import builtins
import unicodedata
import unittest
from unittest import mock

from cee.extraction.text_normalization import normalize_extracted_text

# "الذاكرة" stored in visual (glyph) order with plain base letters (no presentation forms).
VISUAL_MEMORY = "\u0629\u0631\u0643\u0627\u0630\u0644\u0627"
LOGICAL_MEMORY = "\u0627\u0644\u0630\u0627\u0643\u0631\u0629"
# "با" in logical order using isolated presentation forms (U+FE8F beh, U+FE8D alef).
LOGICAL_PRESENTATION = "\uFE8F\uFE8D"
# "تم تحليل البيانات" (logical) and its reversal, neither containing ة nor ى.
LOGICAL_NO_FINAL = "\u062A\u0645 \u062A\u062D\u0644\u064A\u0644 \u0627\u0644\u0628\u064A\u0627\u0646\u0627\u062A"
VISUAL_NO_FINAL = "\u062A\u0627\u0646\u0627\u064A\u0628\u0644\u0627 \u0644\u064A\u0644\u062D\u062A \u0645\u062A"


def _bidi_available() -> bool:
    try:
        import bidi  # noqa: F401
        return True
    except ImportError:
        return False


class TextNormalizationTests(unittest.TestCase):
    def test_empty_text_is_untouched(self):
        self.assertEqual(normalize_extracted_text(""), ("", "none"))

    def test_pure_ascii_is_untouched(self):
        self.assertEqual(normalize_extracted_text("hello world"), ("hello world", "none"))

    def test_non_arabic_nfkc_normalization(self):
        self.assertEqual(normalize_extracted_text("\ufb01"), ("fi", "nfc"))

    def test_logical_arabic_is_not_reordered(self):
        text, mode = normalize_extracted_text(LOGICAL_MEMORY)
        self.assertEqual(mode, "nfc")
        self.assertEqual(text, LOGICAL_MEMORY)

    def test_logical_presentation_forms_are_left_alone(self):
        # Presentation forms in logical order must not trigger reordering.
        text, mode = normalize_extracted_text(LOGICAL_PRESENTATION)
        self.assertEqual(mode, "nfc")
        self.assertEqual(text, "\u0628\u0627")

    def test_persian_urdu_text_is_not_converted(self):
        # Legitimate Farsi Yeh / Urdu Heh must not be remapped in clean logical text.
        text, mode = normalize_extracted_text("\u06CC\u06BE")
        self.assertEqual(mode, "nfc")
        self.assertEqual(text, "\u06CC\u06BE")

    def test_bidi_unavailable_is_signaled_not_swallowed(self):
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "bidi" or name.startswith("bidi."):
                raise ImportError("python-bidi not installed")
            return real_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=fake_import):
            text, mode = normalize_extracted_text(VISUAL_MEMORY)
        self.assertEqual(mode, "bidi-unavailable")
        self.assertEqual(text, unicodedata.normalize("NFKC", VISUAL_MEMORY))

    def test_logical_arabic_without_final_letters_is_not_reordered(self):
        text, mode = normalize_extracted_text(LOGICAL_NO_FINAL)
        self.assertEqual(mode, "nfc")
        self.assertEqual(text, LOGICAL_NO_FINAL)

    @unittest.skipUnless(_bidi_available(), "python-bidi is not installed")
    def test_visual_arabic_without_final_letters_is_reordered(self):
        text, mode = normalize_extracted_text(VISUAL_NO_FINAL)
        self.assertEqual(mode, "nfc+bidi")
        self.assertEqual(text, LOGICAL_NO_FINAL)

    @unittest.skipUnless(_bidi_available(), "python-bidi is not installed")
    def test_visual_arabic_is_reordered_to_logical(self):
        text, mode = normalize_extracted_text(VISUAL_MEMORY)
        self.assertEqual(mode, "nfc+bidi")
        self.assertEqual(text, LOGICAL_MEMORY)


if __name__ == "__main__":
    unittest.main()
