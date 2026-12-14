"""Strict production dispatch for versioned CEE domain profiles.

The global profile catalogue may include experimental and reference-only
methods. This registry deliberately admits production handlers only for
profiles whose lifecycle is IMPLEMENTED.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from ..platform import ProfileLifecycle, get_profile, list_profiles


class ProfileRunnerError(RuntimeError):
    """Base class for registry and execution-policy failures."""


class ProfileRunnerNotFoundError(ProfileRunnerError):
    """The requested profile is not registered in the platform catalogue."""


class ProfileRunnerUnavailableError(ProfileRunnerError):
    """The profile is known but is not approved for production execution."""


class ProfileRunnerVersionError(ProfileRunnerError):
    """The requested profile version is not the registered implementation."""


class ProfileRunnerRequiresWorkerError(ProfileRunnerError):
    """The profile is long-running and must be dispatched through a durable worker."""


class ProfileRunnerCoverageError(ProfileRunnerError):
    """A trusted coverage contract is required but no trusted resolver is available."""


class ProfileRunnerInputContractError(ValueError):
    """The generic profile input does not satisfy its declared contract."""


ProfileHandler = Callable[..., dict[str, Any]]
CoverageResolver = Callable[..., Any]


@dataclass(frozen=True)
class ProfileRunnerRegistration:
    profile_id: str
    profile_version: str
    input_contract: Mapping[str, Any]
    execution_mode: str
    coverage_policy: str
    handler: ProfileHandler


class ProfileRunnerRegistry:
    """Version-aware dispatch registry separate from domain verdict semantics."""

    def __init__(self, *, coverage_resolver: CoverageResolver | None = None) -> None:
        self._registrations: dict[str, ProfileRunnerRegistration] = {}
        self._coverage_resolver = coverage_resolver

    def register(
        self,
        *,
        profile_id: str,
        profile_version: str,
        input_contract: Mapping[str, Any],
        execution_mode: str,
        coverage_policy: str,
        handler: ProfileHandler,
    ) -> None:
        profile = get_profile(profile_id)
        if profile.lifecycle is not ProfileLifecycle.IMPLEMENTED:
            raise ProfileRunnerUnavailableError(
                f"profile {profile_id!r} is {profile.lifecycle.value}; only implemented profiles may be registered"
            )
        if profile.version != profile_version:
            raise ProfileRunnerVersionError(
                f"profile {profile_id!r} version {profile_version!r} does not match implemented version {profile.version!r}"
            )
        if execution_mode not in {"short_sync", "durable_worker"}:
            raise ValueError("execution_mode must be short_sync or durable_worker")
        if coverage_policy not in {"not_required", "trusted_required"}:
            raise ValueError("coverage_policy must be not_required or trusted_required")
        if not callable(handler):
            raise TypeError("profile handler must be callable")
        if profile_id in self._registrations:
            raise ValueError(f"profile runner {profile_id!r} is already registered")
        if not isinstance(input_contract, Mapping):
            raise TypeError("input_contract must be a mapping")
        self._registrations[profile_id] = ProfileRunnerRegistration(
            profile_id=profile_id,
            profile_version=profile_version,
            input_contract=dict(input_contract),
            execution_mode=execution_mode,
            coverage_policy=coverage_policy,
            handler=handler,
        )

    def describe(self) -> list[dict[str, Any]]:
        """List every catalogue profile without making experimental profiles runnable."""
        result: list[dict[str, Any]] = []
        for profile in list_profiles():
            profile_id = str(profile["profile_id"])
            registration = self._registrations.get(profile_id)
            lifecycle = str(profile["lifecycle"])
            version = str(profile["version"])
            available = bool(
                lifecycle == ProfileLifecycle.IMPLEMENTED.value
                and registration is not None
                and registration.profile_version == version
                and registration.execution_mode == "short_sync"
                and (
                    registration.coverage_policy == "not_required"
                    or self._coverage_resolver is not None
                )
            )
            if lifecycle != ProfileLifecycle.IMPLEMENTED.value:
                reason = f"profile lifecycle is {lifecycle}; production runner only accepts implemented"
            elif registration is None:
                reason = "no production runner is registered for this profile version"
            elif registration.profile_version != version:
                reason = "registered runner version does not match the catalogue"
            elif registration.execution_mode == "durable_worker":
                reason = "profile requires durable worker dispatch"
            elif registration.coverage_policy == "trusted_required" and self._coverage_resolver is None:
                reason = "trusted evidence coverage service is not configured"
            else:
                reason = None
            result.append({
                **profile,
                "production_runner_available": available,
                "runner_execution_mode": registration.execution_mode if registration else None,
                "runner_input_contract": dict(registration.input_contract) if registration else None,
                "coverage_policy": registration.coverage_policy if registration else None,
                "production_runner_reason": reason,
            })
        return result

    def resolve(self, *, profile_id: str, profile_version: str) -> ProfileRunnerRegistration:
        try:
            profile = get_profile(profile_id)
        except ValueError as exc:
            raise ProfileRunnerNotFoundError(profile_id) from exc
        if profile.lifecycle is not ProfileLifecycle.IMPLEMENTED:
            raise ProfileRunnerUnavailableError(
                f"profile {profile_id!r} is {profile.lifecycle.value}; production execution requires implemented"
            )
        if profile.version != profile_version:
            raise ProfileRunnerVersionError(
                f"requested version {profile_version!r} does not match implemented version {profile.version!r}"
            )
        registration = self._registrations.get(profile_id)
        if registration is None:
            raise ProfileRunnerUnavailableError(
                f"profile {profile_id!r} has no production runner registered"
            )
        if registration.profile_version != profile_version:
            raise ProfileRunnerVersionError("registered runner version does not match the requested version")
        if registration.execution_mode != "short_sync":
            raise ProfileRunnerRequiresWorkerError(
                f"profile {profile_id!r} requires durable worker dispatch"
            )
        if registration.coverage_policy == "trusted_required" and self._coverage_resolver is None:
            raise ProfileRunnerCoverageError(
                f"profile {profile_id!r} requires a trusted evidence coverage service"
            )
        return registration

    def execute(
        self,
        *,
        profile_id: str,
        profile_version: str,
        tenant_id: str,
        case_id: str,
        as_of: Any,
        profile_input: Mapping[str, Any],
    ) -> dict[str, Any]:
        registration = self.resolve(
            profile_id=profile_id,
            profile_version=profile_version,
        )
        if not isinstance(profile_input, Mapping):
            raise ProfileRunnerInputContractError("profile input must be a JSON object")
        coverage_contract = None
        if registration.coverage_policy == "trusted_required":
            coverage_contract = self._coverage_resolver(
                tenant_id=tenant_id,
                case_id=case_id,
                profile_id=profile_id,
                profile_version=profile_version,
                as_of=as_of,
                profile_input=dict(profile_input),
            )
            if coverage_contract is None:
                raise ProfileRunnerCoverageError(
                    "trusted evidence coverage could not be resolved for this run"
                )
        return registration.handler(
            tenant_id=tenant_id,
            case_id=case_id,
            as_of=as_of,
            profile_input=dict(profile_input),
            coverage_contract=coverage_contract,
        )
