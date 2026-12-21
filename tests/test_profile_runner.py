from __future__ import annotations

import unittest

from cee.platform import ProfileLifecycle, get_profile
from cee.profiles.runner import (
    ProfileRunnerCoverageError,
    ProfileRunnerRegistry,
    ProfileRunnerRequiresWorkerError,
    ProfileRunnerUnavailableError,
    ProfileRunnerVersionError,
)


def _register_commitment(
    registry: ProfileRunnerRegistry,
    *,
    execution_mode: str = "short_sync",
    coverage_policy: str = "not_required",
    handler=None,
) -> None:
    profile = get_profile("commitment.quantity_threshold")
    registry.register(
        profile_id=profile.profile_id,
        profile_version=profile.version,
        input_contract={"required": ["commitment"]},
        execution_mode=execution_mode,
        coverage_policy=coverage_policy,
        handler=handler or (lambda **kwargs: {"accepted": True}),
    )


class ProfileRunnerRegistryTests(unittest.TestCase):
    def test_only_implemented_profiles_are_exposed_as_runnable(self):
        registry = ProfileRunnerRegistry()
        _register_commitment(registry)

        profiles = {item["profile_id"]: item for item in registry.describe()}
        commitment = profiles["commitment.quantity_threshold"]
        research = profiles["research.claim_source_review"]
        historical = profiles["historical.juncture_attention"]

        self.assertTrue(commitment["production_runner_available"])
        self.assertEqual(commitment["lifecycle"], ProfileLifecycle.IMPLEMENTED.value)
        # An implemented profile is only runnable once a production handler is registered.
        self.assertFalse(research["production_runner_available"])
        self.assertEqual(research["lifecycle"], ProfileLifecycle.IMPLEMENTED.value)
        self.assertFalse(historical["production_runner_available"])
        self.assertEqual(historical["lifecycle"], ProfileLifecycle.REFERENCE_ONLY.value)

    def test_non_implemented_profile_cannot_be_registered_or_executed(self):
        registry = ProfileRunnerRegistry()
        profile = get_profile("historical.juncture_attention")
        with self.assertRaises(ProfileRunnerUnavailableError):
            registry.register(
                profile_id=profile.profile_id,
                profile_version=profile.version,
                input_contract={},
                execution_mode="short_sync",
                coverage_policy="not_required",
                handler=lambda **kwargs: {},
            )
        with self.assertRaises(ProfileRunnerUnavailableError):
            registry.resolve(profile_id=profile.profile_id, profile_version=profile.version)

    def test_implemented_research_profile_can_be_registered_and_executed(self):
        registry = ProfileRunnerRegistry()
        profile = get_profile("research.claim_source_review")
        seen = {}

        def handler(**kwargs):
            seen.update(kwargs)
            return {"accepted": True}

        registry.register(
            profile_id=profile.profile_id,
            profile_version=profile.version,
            input_contract={"required": ["claim_evidence_id", "source_evidence_id"]},
            execution_mode="short_sync",
            coverage_policy="not_required",
            handler=handler,
        )
        result = registry.execute(
            profile_id=profile.profile_id,
            profile_version=profile.version,
            tenant_id="tenant-1",
            case_id="case-1",
            as_of="2026-12-21T00:00:00Z",
            profile_input={"claim_evidence_id": "ev-claim", "source_evidence_id": "ev-source"},
        )
        self.assertEqual(result, {"accepted": True})
        self.assertEqual(seen["profile_input"]["claim_evidence_id"], "ev-claim")
        self.assertEqual(seen["profile_input"]["source_evidence_id"], "ev-source")

    def test_wrong_profile_version_is_rejected(self):
        registry = ProfileRunnerRegistry()
        _register_commitment(registry)
        with self.assertRaises(ProfileRunnerVersionError):
            registry.resolve(
                profile_id="commitment.quantity_threshold",
                profile_version="0.2",
            )

    def test_durable_worker_profile_cannot_run_through_sync_dispatch(self):
        registry = ProfileRunnerRegistry()
        _register_commitment(registry, execution_mode="durable_worker")
        with self.assertRaises(ProfileRunnerRequiresWorkerError):
            registry.resolve(
                profile_id="commitment.quantity_threshold",
                profile_version="0.1",
            )

    def test_required_coverage_needs_a_trusted_resolver(self):
        registry = ProfileRunnerRegistry()
        _register_commitment(registry, coverage_policy="trusted_required")
        with self.assertRaises(ProfileRunnerCoverageError):
            registry.resolve(
                profile_id="commitment.quantity_threshold",
                profile_version="0.1",
            )

    def test_trusted_coverage_is_resolved_by_server_side_service(self):
        seen = {}
        registry = ProfileRunnerRegistry(
            coverage_resolver=lambda **kwargs: {"coverage_id": "trusted-coverage"}
        )

        def handler(**kwargs):
            seen["coverage_contract"] = kwargs["coverage_contract"]
            return {"accepted": True}

        _register_commitment(
            registry,
            coverage_policy="trusted_required",
            handler=handler,
        )
        result = registry.execute(
            profile_id="commitment.quantity_threshold",
            profile_version="0.1",
            tenant_id="tenant-1",
            case_id="case-1",
            as_of="2026-12-14T00:00:00Z",
            profile_input={"commitment": {}},
        )
        self.assertEqual(result, {"accepted": True})
        self.assertEqual(seen["coverage_contract"], {"coverage_id": "trusted-coverage"})

    def test_current_commitment_registration_is_not_coverage_decorated(self):
        registry = ProfileRunnerRegistry()
        _register_commitment(registry)
        result = registry.execute(
            profile_id="commitment.quantity_threshold",
            profile_version="0.1",
            tenant_id="tenant-1",
            case_id="case-1",
            as_of="2026-12-14T00:00:00Z",
            profile_input={"commitment": {}},
        )
        self.assertEqual(result, {"accepted": True})


if __name__ == "__main__":
    unittest.main()
