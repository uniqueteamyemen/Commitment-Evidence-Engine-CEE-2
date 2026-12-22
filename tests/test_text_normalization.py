"""Unit tests for deterministic extracted-text normalization (Arabic visual-to-logical)."""

from __future__ import annotations

import unittest

from cee.extraction.text_normalization import normalize_extracted_text

# "الذاكرة" stored in visual (glyph) order with Arabic Presentation Forms.
VISUAL_MEMORY = "\u0629\u0631\uFEDB\u0627\u0630\uFEDF\u0627"
LOGICAL_MEMORY = "\u0627\u0644\u0630\u0627\u0643\u0631\u0629"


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

    def test_urdu_farsi_artifact_substitution(self):
        # Farsi Yeh (U+06CC) -> Arabic Yeh; Heh Doachashmee (U+06BE) -> Arabic Heh.
        text, mode = normalize_extracted_text("\u06CC\u06BE")
        self.assertEqual(mode, "nfc")
        self.assertEqual(text, "\u064A\u0647")

    def test_visual_arabic_is_reordered_to_logical(self):
        try:
            import bidi  # noqa: F401
        except ImportError:
            self.skipTest("python-bidi is not installed")
        text, mode = normalize_extracted_text(VISUAL_MEMORY)
        self.assertEqual(mode, "nfc+bidi")
        self.assertEqual(text, LOGICAL_MEMORY)


if __name__ == "__main__":
    unittest.main()
