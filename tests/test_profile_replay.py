from __future__ import annotations

import copy
import unittest
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

from cee.judge import RULESET_VERSION
from cee.platform import seal_assessment
from cee.profiles.commitment import assess_commitment
from cee.profiles.replay import ReplayVersionMismatchError, replay_commitment_run
from cee.profiles.run_limitations import run_limitations
from cee.schema import format_timestamp, sha256_hex
from helpers import BASE, make_commitment, make_evidence, make_signal, quantity_payload

AS_OF = BASE + timedelta(days=10)


def _sealed_output(
    commitment,
    evidence,
    signals,
):
    envelope = assess_commitment(
        assessment_id="assessment-1",
        commitment=commitment,
        evidence=evidence,
        signals=signals,
        coverage=None,
        as_of=AS_OF,
        ruleset_version=RULESET_VERSION,
    )
    return seal_assessment(replace(
        envelope,
        limitations=tuple(dict.fromkeys((
            *envelope.limitations,
            *run_limitations(
                profile_id="commitment.quantity_threshold",
                profile_version="0.1",
                coverage_supplied=False,
            ),
        ))),
    ))


def _rows():
    commitment = make_commitment()
    source = make_evidence("ev-source")
    event = make_evidence("ev-event", recorded_at=BASE + timedelta(days=2))
    signal = make_signal(
        "sig-1",
        "execution_progressed",
        evidence_id="ev-event",
        event_at=BASE + timedelta(days=2),
        recorded_at=BASE + timedelta(days=2),
        payload=quantity_payload("k-1", 40),
    )
    evidence = [source, event]
    signals = [signal]
    output = _sealed_output(commitment, evidence, signals).to_dict()
    profile_input = {
        "commitment": commitment.to_dict(),
        "evidence": [item.to_dict() for item in evidence],
        "normalizations": [],
        "signals": [item.to_dict() for item in signals],
        "as_of": format_timestamp(AS_OF),
    }
    manifest = {
        "run_id": "run-1",
        "case_id": "case-1",
        "profile_id": "commitment.quantity_threshold",
        "profile_version": "0.1",
        "ruleset_version": RULESET_VERSION,
        "as_of": format_timestamp(AS_OF),
        "software_commit_sha": "0123456789abcdef0123456789abcdef01234567",
        "created_at": format_timestamp(AS_OF),
        "inputs": [],
        "evidence_refs": [],
        "profile_input_sha256": sha256_hex(profile_input),
    }
    manifest["manifest_sha256"] = sha256_hex(manifest)
    manifest_row = SimpleNamespace(
        payload_json={"manifest": manifest, "profile_input": profile_input},
        manifest_sha256=manifest["manifest_sha256"],
    )
    result_row = SimpleNamespace(
        output_json=output,
        output_sha256=output["output_sha256"],
        result_id="result-1",
    )
    return manifest_row, result_row, manifest, output


class ProfileReplayTests(unittest.TestCase):
    def test_replay_reproduces_stored_result_without_new_state(self):
        manifest_row, result_row, manifest, output = _rows()
        replay = replay_commitment_run(manifest_row, result_row)

        self.assertTrue(replay["comparison"]["identical"])
        self.assertEqual(replay["comparison"]["differences"], [])
        self.assertEqual(replay["replayed_result"], output)
        self.assertEqual(replay["replayed_output_sha256"], output["output_sha256"])
        self.assertEqual(replay["manifest_sha256"], manifest["manifest_sha256"])
        self.assertIn("no new repository state", replay["input_source"])

    def test_replay_reports_differences_and_reason(self):
        manifest_row, result_row, _, output = _rows()
        tampered = copy.deepcopy(output)
        tampered["result_payload"]["primary_status"] = "FULFILLED"
        tampered["output_sha256"] = sha256_hex({
            key: value for key, value in tampered.items() if key != "output_sha256"
        })
        result_row.output_json = tampered
        result_row.output_sha256 = tampered["output_sha256"]

        replay = replay_commitment_run(manifest_row, result_row)

        self.assertFalse(replay["comparison"]["identical"])
        paths = [item["path"] for item in replay["comparison"]["differences"]]
        self.assertIn("$.result_payload.primary_status", paths)
        self.assertTrue(replay["comparison"]["reason"])

    def test_replay_refuses_unimplemented_recorded_ruleset(self):
        manifest_row, result_row, manifest, _ = _rows()
        manifest["ruleset_version"] = "judge/9.9"
        manifest["manifest_sha256"] = sha256_hex({
            key: value for key, value in manifest.items() if key != "manifest_sha256"
        })
        manifest_row.manifest_sha256 = manifest["manifest_sha256"]

        with self.assertRaises(ReplayVersionMismatchError):
            replay_commitment_run(manifest_row, result_row)


if __name__ == "__main__":
    unittest.main()
