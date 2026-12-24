from unittest import TestCase

from cee.profiles.claim_decomposition import decompose_claim


class ClaimDecompositionTests(TestCase):
    def test_decomposes_on_semicolon_and_waw_with_anchors(self):
        text = (
            "تواجه الشركات غير المصرح بها ارتفاعاً في الارتجاعات.4؛ "
            "حيث تستعين مؤسسات بشرائط تقييم المخاطر مثل Plaid Signal "
            "للحد من ACH بنسبة 50% واألنماط قبل الخصم.4"
        )
        result = decompose_claim(text)
        self.assertEqual(result["status"], "decomposed")
        claims = result["claims"]
        self.assertEqual(len(claims), 3)
        self.assertEqual(claims[0]["anchors"], [])
        self.assertIn("Plaid", claims[1]["anchors"])
        self.assertIn("Signal", claims[1]["anchors"])
        self.assertIn("50", claims[1]["anchors"])
        self.assertNotIn("4", claims[1]["anchors"])
        self.assertEqual(claims[2]["anchors"], [])

    def test_unresolved_when_no_boundary(self):
        result = decompose_claim("جملة واحدة بلا فواصل")
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["status_label"], "غير محسوم")
        self.assertEqual(result["claims"], [])

    def test_waw_inside_word_is_not_a_boundary(self):
        result = decompose_claim("مثال واقعي من القطاع")
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["claims"], [])
