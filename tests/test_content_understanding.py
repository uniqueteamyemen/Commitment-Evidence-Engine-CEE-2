from unittest import TestCase

from cee.extraction.content_understanding import build_content_frame, match_frames


class ContentFrameTests(TestCase):
    def test_english_negation_is_detected(self):
        frame = build_content_frame("The shipment was not delivered to the port.")
        self.assertTrue(frame.negation)

    def test_arabic_negation_is_detected(self):
        frame = build_content_frame("لم تصل الشحنة إلى الميناء.")
        self.assertTrue(frame.negation)

    def test_positive_sentence_is_not_negated(self):
        frame = build_content_frame("The shipment was delivered to the port.")
        self.assertFalse(frame.negation)

    def test_english_words_containing_no_or_not_are_not_negation(self):
        for text in (
            "The economics of innovation and knowledge.",
            "This is notably a failure of the system.",
        ):
            self.assertFalse(build_content_frame(text).negation, text)

    def test_arabic_words_containing_la_or_ma_are_not_negation(self):
        for text in (
            "الاقتصاد والمال والإعلان",
            "السلام والماكينة",
        ):
            self.assertFalse(build_content_frame(text).negation, text)

    def test_arabic_idiomatic_ghayr_is_not_sentence_negation(self):
        frame = build_content_frame("المرتجعات غير المصرح بها مرتفعة")
        self.assertFalse(frame.negation)
        self.assertEqual(frame.negated_sentences, ())
        self.assertTrue(frame.negation_not_assessed_sentences)

    def test_arabic_lam_reduction_is_still_negation(self):
        frame = build_content_frame("لم يخفض التكاليف")
        self.assertTrue(frame.negation)
        self.assertIn("لم يخفض التكاليف", frame.negated_sentences)

    def test_english_un_and_non_prefixed_words_are_not_sentence_negation(self):
        frame = build_content_frame(
            "The report cites unauthorized transactions and non-compliant activity."
        )
        self.assertFalse(frame.negation)
        self.assertEqual(frame.negated_sentences, ())

    def test_quantities_and_years_are_extracted(self):
        frame = build_content_frame("420 boxes shipped to Aden in 2025, 3.5% growth.")
        self.assertIn(("420", "boxes"), frame.quantities)
        self.assertIn(("3.5", "%"), frame.quantities)
        self.assertIn("2025", frame.years)

    def test_exception_clause_is_captured(self):
        frame = build_content_frame("Growth was positive except in the third quarter.")
        self.assertTrue(frame.exceptions)
        self.assertTrue(any("third quarter" in e for e in frame.exceptions))

    def test_negation_disagreement_is_flagged(self):
        claim = build_content_frame("The service was not interrupted.")
        source = build_content_frame("The service was interrupted.")
        result = match_frames(claim, source)
        self.assertFalse(result["negation_agrees"])
        self.assertTrue(result["claim_negated"])
        self.assertFalse(result["source_negated"])

    def test_structural_overlap_computes_matched_and_missing(self):
        claim = build_content_frame("B2B saas friendly fraud prevention")
        source = build_content_frame("B2B saas friendly fraud prevention glossary")
        result = match_frames(claim, source)
        self.assertEqual(result["core_overlap"], 1.0)
        self.assertIn("fraud", result["matched_tokens"])
        self.assertEqual(result["missing_tokens"], [])

    def test_negation_is_compared_on_matching_sentences_not_whole_text(self):
        # Whole-text booleans would both be True (each text has one negated
        # sentence), but the matched sentences disagree.
        claim = build_content_frame("The service was not interrupted. It was fast.")
        source = build_content_frame("The service was interrupted. It was never slow.")
        result = match_frames(claim, source)
        self.assertTrue(result["claim_negated"])
        self.assertTrue(result["source_negated"])
        self.assertFalse(result["negation_agrees"])
        self.assertEqual(len(result["negation_pairs"]), 1)
        self.assertFalse(result["negation_pairs"][0]["agrees"])

    def test_negation_agrees_between_matching_negated_sentences(self):
        claim = build_content_frame("The service was not interrupted. Costs were low.")
        source = build_content_frame("The service was not interrupted. Revenue rose.")
        result = match_frames(claim, source)
        self.assertTrue(result["negation_agrees"])

    def test_unmatched_negated_sentence_leaves_negation_unresolved(self):
        claim = build_content_frame("The service was not interrupted. Zzzz qqqq.")
        source = build_content_frame("Completely unrelated text.")
        result = match_frames(claim, source)
        self.assertIsNone(result["negation_agrees"])
        self.assertTrue(result["negation_unresolved_sentences"])

    def test_low_token_overlap_leaves_negation_unresolved(self):
        claim = build_content_frame("The service was not interrupted.")
        source = build_content_frame("The service was unavailable.")
        result = match_frames(claim, source)
        self.assertIsNone(result["negation_agrees"])

    def test_ghayr_sentence_leaves_negation_not_assessed_in_match(self):
        claim = build_content_frame("Plaid Signal يقلل الارتجاعات غير المصرح بها")
        source = build_content_frame("Plaid Signal reduces unauthorized returns")
        result = match_frames(claim, source)
        self.assertIsNone(result["negation_agrees"])
        self.assertTrue(result["negation_not_assessed_sentences"])
