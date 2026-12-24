import unittest

from cee.profiles.frozen_understanding import (
    UNDERSTANDING_FIELDS,
    evaluate_frozen_understanding,
    seal_understanding_artifact,
    verify_understanding_artifact,
)


CLAIM_TEXT = "Plaid Signal reduces ACH returns by up to 50%"
SOURCE_TEXT = "Plaid Signal delivers real-time ACH risk scoring, lowering return risk by as much as 50%"


def _representation(**overrides):
    base = {
        "entity": {"values": []},
        "relation_direction": {"values": []},
        "quantity_unit": {"values": []},
        "time": {"values": []},
        "negation": {"values": []},
        "exception": {"values": []},
        "scope": {"values": []},
        "causality": {"values": []},
    }
    base.update(overrides)
    return base


def _artifacts():
    claim_rep = _representation(
        entity={"values": ["Plaid Signal", "ACH returns"]},
        relation_direction={"values": [
            {"subject": "Plaid Signal", "relation": "reduce", "object": "ACH returns", "direction": "decrease"}
        ]},
        quantity_unit={"values": [{"value": "50", "unit": "%", "qualifier": "up to"}]},
        negation={"values": [{"polarity": "not_assessed", "marker": "غير المصرح بها"}]},
        scope={"values": ["ACH returns"]},
        causality={"values": [{"type": "causal"}]},
    )
    source_rep = _representation(
        entity={"values": ["Plaid Signal", "ACH returns", "ACH return risk"]},
        relation_direction={"values": [
            {"subject": "Plaid Signal", "relation": "lower", "object": "ACH return risk", "direction": "decrease"}
        ]},
        quantity_unit={"values": [{"value": "50", "unit": "%", "qualifier": "as much as"}]},
        negation={"values": [{"polarity": "affirmative"}]},
        scope={"values": ["ACH returns"]},
        causality={"values": [{"type": "causal"}]},
    )
    common = dict(model="deepseek-flash", model_version="test", instructions="test instructions")
    claim_artifact = seal_understanding_artifact(
        kind="claim", created_at="2026-12-24T17:00:00Z",
        input_sha256=__import__("hashlib").sha256(CLAIM_TEXT.encode("utf-8")).hexdigest(),
        representation=claim_rep, **common,
    )
    source_artifact = seal_understanding_artifact(
        kind="source", created_at="2026-12-24T17:01:00Z",
        input_sha256=__import__("hashlib").sha256(SOURCE_TEXT.encode("utf-8")).hexdigest(),
        representation=source_rep, **common,
    )
    return {"claim": claim_artifact, "source": source_artifact}


class FrozenUnderstandingTests(unittest.TestCase):
    def test_sealed_artifact_verifies_and_tamper_is_rejected(self):
        artifacts = _artifacts()
        claim = artifacts["claim"]
        verify_understanding_artifact(
            claim, kind="claim",
            input_sha256=__import__("hashlib").sha256(CLAIM_TEXT.encode("utf-8")).hexdigest(),
        )
        tampered = dict(claim)
        tampered["representation"] = dict(claim["representation"], entity={"values": ["tampered"]})
        with self.assertRaises(ValueError):
            verify_understanding_artifact(
                tampered, kind="claim",
                input_sha256=__import__("hashlib").sha256(CLAIM_TEXT.encode("utf-8")).hexdigest(),
            )

    def test_input_sha_mismatch_is_rejected(self):
        artifacts = _artifacts()
        with self.assertRaises(ValueError):
            verify_understanding_artifact(
                artifacts["claim"], kind="claim", input_sha256="0" * 64,
            )

    def test_field_comparison_verdicts_and_no_aggregate_verdict(self):
        artifacts = _artifacts()
        result = evaluate_frozen_understanding(
            artifacts, claim_text=CLAIM_TEXT, source_text=SOURCE_TEXT,
        )
        self.assertEqual(result["contract"], "frozen-understanding/0.1")
        self.assertEqual(len(result["field_comparisons"]), len(UNDERSTANDING_FIELDS))
        verdicts = {item["field"]: item["verdict"] for item in result["field_comparisons"]}
        self.assertEqual(verdicts, {
            "entity": "match",
            "relation_direction": "match",
            "quantity_unit": "match",
            "time": "not_found",
            "negation": "unresolved",
            "exception": "not_found",
            "scope": "match",
            "causality": "match",
        })
        self.assertNotIn("verdict", result)
        self.assertNotIn("supported", result)
        self.assertNotIn("refuted", result)
        for item in result["field_comparisons"]:
            self.assertIn("basis", item)
            self.assertIn("source_excerpt", item)
            self.assertIn("claim_excerpt", item)
            self.assertIn("frozen_understanding.py:", item["code_ref"])

    def test_quantity_mismatch_is_reported(self):
        artifacts = _artifacts()
        source_rep = artifacts["source"]["representation"]
        source_rep = dict(source_rep, quantity_unit={"values": [{"value": "40", "unit": "%"}]})
        artifacts["source"] = seal_understanding_artifact(
            kind="source", model="deepseek-flash", model_version="test",
            instructions="test instructions", created_at="2026-12-24T17:01:00Z",
            input_sha256=__import__("hashlib").sha256(SOURCE_TEXT.encode("utf-8")).hexdigest(),
            representation=source_rep,
        )
        result = evaluate_frozen_understanding(
            artifacts, claim_text=CLAIM_TEXT, source_text=SOURCE_TEXT,
        )
        verdicts = {item["field"]: item["verdict"] for item in result["field_comparisons"]}
        self.assertEqual(verdicts["quantity_unit"], "mismatch")
