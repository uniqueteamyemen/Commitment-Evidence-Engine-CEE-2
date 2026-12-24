import hashlib
import unittest

from cee.profiles.frozen_understanding import (
    UNDERSTANDING_FIELDS,
    _compare_causality,
    _compare_entity,
    _compare_quantity_unit,
    _compare_relation_direction,
    _compare_scope,
    evaluate_frozen_understanding,
    seal_understanding_artifact,
    verify_understanding_artifact,
)


CLAIM_TEXT = "Plaid Signal reduces ACH returns by up to 50%"
SOURCE_TEXT = (
    "Plaid Signal delivers real-time ACH risk scoring, lowering return risk "
    "by as much as 50% by helping businesses assess transaction risk before submission"
)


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
        causality={"values": [{
            "type": "causal",
            "mechanism": "balance-prediction analysis and account-behaviour patterns before sending the debit order",
        }]},
    )
    source_rep = _representation(
        entity={"values": ["Plaid Signal", "ACH return risk", "ACH risk scoring"]},
        relation_direction={"values": [
            {"subject": "Plaid Signal", "relation": "lower", "object": "ACH return risk", "direction": "decrease"}
        ]},
        quantity_unit={"values": [{"value": "50", "unit": "%", "qualifier": "as much as"}]},
        negation={"values": [{"polarity": "affirmative"}]},
        scope={"values": ["ACH return risk"]},
        causality={"values": [{
            "type": "causal",
            "mechanism": "helping businesses assess transaction risk before submission",
        }]},
    )
    common = dict(
        model="deepseek-flash",
        provider_model_label="deepseek-flash",
        model_version="unavailable",
        instructions="test instructions",
    )
    claim_artifact = seal_understanding_artifact(
        kind="claim", created_at="2026-12-24T17:00:00Z",
        input_sha256=hashlib.sha256(CLAIM_TEXT.encode("utf-8")).hexdigest(),
        representation=claim_rep, **common,
    )
    source_artifact = seal_understanding_artifact(
        kind="source", created_at="2026-12-24T17:01:00Z",
        input_sha256=hashlib.sha256(SOURCE_TEXT.encode("utf-8")).hexdigest(),
        representation=source_rep, **common,
    )
    return {"claim": claim_artifact, "source": source_artifact}


class FrozenUnderstandingTests(unittest.TestCase):
    def test_sealed_artifact_verifies_and_tamper_is_rejected(self):
        artifacts = _artifacts()
        claim = artifacts["claim"]
        verify_understanding_artifact(
            claim, kind="claim",
            input_sha256=hashlib.sha256(CLAIM_TEXT.encode("utf-8")).hexdigest(),
        )
        tampered = dict(claim)
        tampered["representation"] = dict(claim["representation"], entity={"values": ["tampered"]})
        with self.assertRaises(ValueError):
            verify_understanding_artifact(
                tampered, kind="claim",
                input_sha256=hashlib.sha256(CLAIM_TEXT.encode("utf-8")).hexdigest(),
            )

    def test_seal_carries_prompt_sha_and_provider_label(self):
        artifacts = _artifacts()
        claim = artifacts["claim"]
        self.assertEqual(
            claim["prompt_sha256"],
            hashlib.sha256(claim["instructions"].encode("utf-8")).hexdigest(),
        )
        self.assertEqual(claim["provider_model_label"], "deepseek-flash")
        self.assertEqual(claim["model_version"], "unavailable")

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
            "entity": "partial",
            "relation_direction": "partial",
            "quantity_unit": "match",
            "time": "not_found",
            "negation": "unresolved",
            "exception": "not_found",
            "scope": "unresolved",
            "causality": "unresolved",
        })
        self.assertNotIn("verdict", result)
        self.assertNotIn("supported", result)
        self.assertNotIn("refuted", result)
        for item in result["field_comparisons"]:
            self.assertIn("basis", item)
            self.assertIn("source_excerpt", item)
            self.assertIn("claim_excerpt", item)
            self.assertIn("frozen_understanding.py:", item["code_ref"])

    def test_entity_short_shared_token_is_not_match(self):
        verdict, basis = _compare_entity(["ACH returns"], ["ACH return risk"])
        self.assertNotEqual(verdict, "match")
        self.assertEqual(verdict, "unresolved")
        self.assertIn("shared ['ach']", basis)

    def test_entity_full_entity_match_is_match(self):
        verdict, _basis = _compare_entity(["ACH returns"], ["ACH returns"])
        self.assertEqual(verdict, "match")
        verdict, _basis = _compare_entity(["Plaid Signal", "ACH returns"], ["Plaid Signal", "ACH return risk"])
        self.assertEqual(verdict, "partial")

    def test_relation_direction_grades_subject_object_coverage(self):
        claim = [{"subject": "Plaid Signal", "relation": "reduce", "object": "ACH returns", "direction": "decrease"}]
        source = [{"subject": "Plaid Signal", "relation": "lower", "object": "ACH return risk", "direction": "decrease"}]
        verdict, basis = _compare_relation_direction(claim, source)
        self.assertEqual(verdict, "partial")
        self.assertIn("shared ['ach', 'plaid', 'signal']", basis)

    def test_scope_short_shared_token_is_not_match(self):
        verdict, _basis = _compare_scope(["ACH returns"], ["ACH return risk"])
        self.assertEqual(verdict, "unresolved")

    def test_quantity_qualifier_rules(self):
        def q(value, unit, qualifier=None):
            item = {"value": value, "unit": unit}
            if qualifier is not None:
                item["qualifier"] = qualifier
            return [item]
        self.assertEqual(_compare_quantity_unit(q("50", "%", "up to"), q("50", "%"))[0], "unresolved")
        self.assertEqual(_compare_quantity_unit(q("50", "%", "up to"), q("50", "%", "as much as"))[0], "match")
        self.assertIn("compatible", _compare_quantity_unit(q("50", "%", "up to"), q("50", "%", "as much as"))[1])
        self.assertEqual(_compare_quantity_unit(q("50", "%", "up to"), q("50", "%", "exactly"))[0], "partial")
        self.assertEqual(_compare_quantity_unit(q("50", "%", "up to"), q("50", "%", "up to"))[0], "match")

    def test_causality_compares_mechanism_not_only_type(self):
        claim = [{"type": "causal", "mechanism": "balance-prediction analysis and account-behaviour patterns before sending the debit order"}]
        source = [{"type": "causal", "mechanism": "helping businesses assess transaction risk before submission"}]
        verdict, basis = _compare_causality(claim, source)
        self.assertEqual(verdict, "unresolved")
        self.assertIn("shared []", basis)
        same = [{"type": "causal", "mechanism": "balance-prediction analysis and account-behaviour patterns before sending the debit order"}]
        self.assertEqual(_compare_causality(claim, same)[0], "match")

    def test_quantity_mismatch_is_reported(self):
        artifacts = _artifacts()
        source_rep = artifacts["source"]["representation"]
        source_rep = dict(source_rep, quantity_unit={"values": [{"value": "40", "unit": "%"}]})
        artifacts["source"] = seal_understanding_artifact(
            kind="source", model="deepseek-flash", provider_model_label="deepseek-flash",
            model_version="unavailable", instructions="test instructions",
            created_at="2026-12-24T17:01:00Z",
            input_sha256=hashlib.sha256(SOURCE_TEXT.encode("utf-8")).hexdigest(),
            representation=source_rep,
        )
        result = evaluate_frozen_understanding(
            artifacts, claim_text=CLAIM_TEXT, source_text=SOURCE_TEXT,
        )
        verdicts = {item["field"]: item["verdict"] for item in result["field_comparisons"]}
        self.assertEqual(verdicts["quantity_unit"], "mismatch")
