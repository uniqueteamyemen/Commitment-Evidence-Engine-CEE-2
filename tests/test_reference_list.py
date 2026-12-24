"""Acceptance tests for the numbered reference-list parser, from the real thesis document."""

from __future__ import annotations

import unittest

from cee.extraction.reference_list import (
    _extract_url,
    extract_inline_citations,
    extract_reference_entries,
    link_sentence_citations,
    parse_reference_list,
)

REFERENCES = """\
Works cited
1. Three Predictions for Sovereign Cloud in 2026 - Broadcom News and Stories,
accessed February 27, 2026,
https://news.broadcom.com/sovereign-cloud/three-predictions-for-sovereign-cl
oud-in-2026
2. A new era of self-reliance: Navigating technology sovereignty - Deloitte,
accessed February 27, 2026,
https://www.deloitte.com/us/en/insights/industry/technology/technology-media-a
nd-telecom-predictions/2026/tech-sovereignty.html
3. \u0645\u062d\u0627\u062f\u062b\u0629 \u0627\u0644\u0628\u0648\u062a\u0642\u0629.docx
4. Valori: A Deterministic Memory Substrate for AI Systems - arXiv, accessed
February 27, 2026, https://arxiv.org/html/2512.22280v1
5. CXLAimPod: CXL Memory is all you need in AI era - ResearchGate, accessed
February 27, 2026,
https://www.researchgate.net/publication/394920922_CXLAimPod_CXL_Memory_
is_all_you_need_in_AI_era
6. Reproducible scientific simulations using ideas from distributed ledger
technology - Electronic Communications of the EASST, accessed February 27,
2026, https://eceasst.org/index.php/eceasst/article/download/2687/2804/3570
7. Position: Beyond Euclidean \u2013 Foundation Models Should Embrace Non-Euclidean
Geometries - arXiv, accessed February 27, 2026,
https://arxiv.org/html/2504.08896v2
8. Riemannian online learning | Foundations and Trends in Optimization | Emerald
Publishing, accessed February 27, 2026,
https://www.emerald.com/ftopt/article/9/3/248/1337292/Riemannian-online-learni
ng
9. Graph geometry interaction learning Author - Griffith Research Online, accessed
February 27, 2026,
https://research-repository.griffith.edu.au/bitstreams/335fcfa4-dd1b-4263-b1a3-
d6abf7c639a5/download
10. ISO 20022 in bytes for payments: Maintaining the momentum in 2025 - Swift,
accessed February 27, 2026,
https://www.swift.com/news-events/news/iso-20022-bytes-payments-maintainin
g-momentum-2025
11. Gartner Top 10 Strategic Technology Trends for 2026, accessed February 27,
2026, https://www.gartner.com/en/articles/top-technology-trends-2026
12. Sovereign Cloud in 2026: Architecture Trade-Obis for Regulated Data and AI
Workloads, accessed February 27, 2026,
https://www.convotis.com/en/news/sovereign-cloud-in-2026-architecture-trade-
obis-for-regulated-data-and-ai-workloads/
13. 2026 Prediction #2: The Evolution of the Sovereign Edge - Nutanix, accessed
February 27, 2026,
https://www.nutanix.com/blog/the-evolution-of-the-sovereign-edge
"""


class ReferenceListParserTests(unittest.TestCase):
    def setUp(self):
        self.entries = parse_reference_list(REFERENCES)

    def test_parses_all_thirteen_entries(self):
        self.assertEqual(len(self.entries), 13)
        self.assertEqual([item["number"] for item in self.entries], list(range(1, 14)))

    def test_rejoins_url_wrapped_across_lines_without_hyphen(self):
        entry = self.entries[0]
        self.assertEqual(
            entry["url"],
            "https://news.broadcom.com/sovereign-cloud/three-predictions-for-sovereign-cloud-in-2026",
        )

    def test_rejoins_url_wrapped_across_lines_preserving_hyphen(self):
        entry = next(item for item in self.entries if item["number"] == 9)
        self.assertEqual(
            entry["url"],
            "https://research-repository.griffith.edu.au/bitstreams/335fcfa4-dd1b-4263-b1a3-d6abf7c639a5/download",
        )

    def test_single_line_url(self):
        entry = next(item for item in self.entries if item["number"] == 4)
        self.assertEqual(entry["url"], "https://arxiv.org/html/2512.22280v1")

    def test_entry_without_url_is_no_url(self):
        entry = next(item for item in self.entries if item["number"] == 3)
        self.assertEqual(entry["url"], None)
        self.assertEqual(entry["status"], "no_url")
        self.assertIn("\u0645\u062d\u0627\u062f\u062b\u0629", entry["title"])

    def test_title_stops_before_accessed(self):
        entry = next(item for item in self.entries if item["number"] == 11)
        self.assertIn("Gartner Top 10 Strategic Technology Trends", entry["title"])
        self.assertNotIn("accessed", entry["title"])

    def test_url_stops_at_boundary_not_glue_trailing_note(self):
        # A space is always a boundary (URLs never contain spaces).
        self.assertEqual(
            _extract_url("https://example.com/path (accessed 2026)"),
            "https://example.com/path",
        )
        # A blank line is a boundary; a single newline is a line-wrap.
        self.assertEqual(
            _extract_url("https://example.com/path\n\nNote after url"),
            "https://example.com/path",
        )
        # A newline before an uppercase note ends the URL; a lowercase
        # continuation is a line-wrap and is re-joined.
        self.assertEqual(
            _extract_url("https://example.com/path\nNote after url"),
            "https://example.com/path",
        )
        self.assertEqual(
            _extract_url("https://example.com/sovereign-cl\noud-in-2026"),
            "https://example.com/sovereign-cloud-in-2026",
        )
        # An uppercase single-word continuation (no space) is still a URL wrap.
        self.assertEqual(
            _extract_url("https://example.com/Sovereign\nCloud"),
            "https://example.com/SovereignCloud",
        )

    def test_url_stops_at_comma_followed_by_digit(self):
        self.assertEqual(
            _extract_url("https://example.com/impact-of-ait-on-mobile-authentication/,13"),
            "https://example.com/impact-of-ait-on-mobile-authentication/",
        )

    def test_glued_comma_number_starts_next_entry(self):
        text = (
            "Works cited\n"
            "12. The Impact of AIT Fraud on Mobile Authentication\n"
            "https://example.com/impact-of-ait-on-mobile-authentic\n"
            "ation/\n"
            ",13. SMS Pumping Fraud Detection Market Research Report\n"
            "https://dataintelo.com/report/sms-pumping-fraud-detection-market\n"
        )
        entries = parse_reference_list(text)
        self.assertEqual([item["number"] for item in entries], [12, 13])
        self.assertEqual(entries[1]["url"], "https://dataintelo.com/report/sms-pumping-fraud-detection-market")


class ReferenceSectionDetectionTests(unittest.TestCase):
    def test_extracts_entries_only_after_works_cited_heading(self):
        text = "Abstract body text\n\nWorks cited\n" + REFERENCES.split("Works cited\n", 1)[1]
        entries = extract_reference_entries(text)
        self.assertEqual(len(entries), 13)

    def test_arabic_numbered_sections_without_heading_yield_zero(self):
        text = (
            "\u062A\u0642\u0631\u064A\u0631 \u062A\u062D\u0644\u064A\u0644\u064A\n"
            "1. \u0648\u0627\u062C\u0647\u0627\u062A \u0628\u0631\u0645\u062C\u0629 \u0627\u0644\u0627\u062A\u0635\u0627\u0644\u0627\u062A\n"
            "2. \u0648\u0627\u062C\u0647\u0627\u062A \u0628\u0631\u0645\u062C\u0629 \u0627\u0644\u0630\u0643\u0627\u0621 \u0627\u0644\u0627\u0635\u0637\u0646\u0627\u0639\u064A\n"
            "3. \u0648\u0627\u062C\u0647\u0627\u062A \u0627\u0644\u0628\u0631\u0645\u062C\u0629 \u0627\u0644\u0645\u0627\u0644\u064A\u0629\n"
        )
        self.assertEqual(extract_reference_entries(text), [])

    def test_english_references_heading_is_detected(self):
        text = "Body\n\nReferences\n1. A Title, accessed 2026, https://example.com/a\n2. B Title, https://example.com/b\n"
        entries = extract_reference_entries(text)
        self.assertEqual([item["number"] for item in entries], [1, 2])
        self.assertEqual(entries[1]["url"], "https://example.com/b")


class InlineCitationTests(unittest.TestCase):
    def test_inline_citations_link_to_entries_and_exclude_decimals(self):
        body = (
            "\u0627\u0644\u062A\u0639\u0642\u064A\u062F.1 "
            "\u0648\u0627\u0644\u0645\u0648\u0632\u0639\u0629.3 "
            "\u0627\u0644\u0645\u0633\u062A\u062E\u062F\u0645\u064A\u0646.13 "
            "\u0642\u064A\u0645\u0629 1.05"
        )
        entries = [
            {"number": 1, "title": "ref1", "url": None, "status": "ok"},
            {"number": 3, "title": "ref3", "url": None, "status": "ok"},
            {"number": 13, "title": "ref13", "url": None, "status": "ok"},
        ]
        citations = extract_inline_citations(body, entries)
        self.assertEqual([c["number"] for c in citations], [1, 3, 13])
        self.assertTrue(all(c["linked"] for c in citations))
        self.assertEqual(citations[0]["reference"]["title"], "ref1")

    def test_inline_citation_unlinked_when_number_missing(self):
        citations = extract_inline_citations("\u062F.99", [])
        self.assertEqual(citations[0]["linked"], False)
        self.assertIsNone(citations[0]["reference"])

    def test_sentence_citations_are_linked_to_entry_and_url(self):
        sentences = [
            "مقدمة عامة عن المخاطر.",
            "تواجه الشركات غير المصرح بها ارتفاعاً في الارتجاعات.4",
            "وتذكر دراسة أخرى النتائج.19",
        ]
        entries = [
            {"number": 4, "title": "Ref 4", "url": "https://example.com/4", "status": "ok"},
            {"number": 19, "title": "Ref 19", "url": "https://example.com/19", "status": "ok"},
        ]
        links = link_sentence_citations(sentences, entries)
        self.assertEqual([link["number"] for link in links], [4, 19])
        self.assertEqual(links[0]["sentence_index"], 1)
        self.assertEqual(links[0]["url"], "https://example.com/4")
        self.assertEqual(links[1]["sentence_index"], 2)
        self.assertEqual(links[1]["title"], "Ref 19")


if __name__ == "__main__":
    unittest.main()
