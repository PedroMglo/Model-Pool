"""CPU-local admission and ranking. External choices are simulation only."""

from datetime import timedelta
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from .contracts import (
    Alternative,
    Availability,
    Contract,
    Count,
    Implementation,
    NonNegative,
    OpaqueId,
    QueueEvidence,
    RoutingDecision,
    Slug,
    Target,
    TimingEstimate,
    Workload,
)


class Account(Contract):
    account_ref: OpaqueId
    provider_id: Slug
    plan_id: Slug
    approved_resources: frozenset[Slug]
    permitted_capabilities: frozenset[Slug]
    interactive_approved: bool = False


class Observation(Contract):
    """Routing fields linked to an account-scoped PR #19 v1 observation."""

    version: Literal["1.0.0", "1.1.0"] = "1.0.0"
    target: Target
    observed_at: AwareDatetime
    valid_until: AwareDatetime | None = None
    source: Literal["synthetic", "local-device-probe"] = "synthetic"
    eligibility: Literal["eligible", "ineligible", "unknown"]
    availability: Availability
    queue: QueueEvidence | None = None
    quota_scope_id: Slug | None = None
    host_memory_free_bytes: Count | None = None
    device_memory_free_bytes: Count | None = None
    device_memory_total_bytes: Count | None = None
    remaining_seconds: Count | None = None
    price_eur_per_hour: NonNegative | None = None

    @model_validator(mode="after")
    def check_values(self):
        if self.source == "local-device-probe" and self.target.external:
            raise ValueError("A local device probe cannot observe a provider resource")
        if self.valid_until is not None and self.valid_until <= self.observed_at:
            raise ValueError("Observation expiry must follow its timestamp")
        if (
            self.device_memory_free_bytes is not None
            and self.device_memory_total_bytes is not None
            and self.device_memory_free_bytes > self.device_memory_total_bytes
        ):
            raise ValueError("Free device memory exceeds total memory")
        return self

    @classmethod
    def from_fixture(cls, profile, account, observation, *, requestable=False):
        """Project the existing schema, preserving unknowns and catalogue scope.

        A fixture supplies account linkage and requestability explicitly. A static
        catalogue entry and a previous allocation cannot establish requestability.
        """
        provider = (profile["provider_id"], profile["plan_id"])
        resource_id = observation["resource_id"]
        if (
            profile["schema_version"] not in ("1.0.0", "1.1.0")
            or observation["schema_version"] not in ("1.0.0", "1.1.0")
            or provider != (observation["provider_id"], observation["plan_id"])
            or provider != (account.provider_id, account.plan_id)
        ):
            raise ValueError("Provider/plan or contract version mismatch")
        resources = [
            resource
            for resource in profile["resources"]
            if resource["resource_id"] == resource_id
        ]
        if len(resources) != 1:
            raise ValueError("Unknown or ambiguous resource")
        resource = resources[0]
        quota = observation["quota"]
        price = quota["current_price_per_hour"]
        queue = observation.get("queue")
        quota_scope = quota.get("scope_id")
        if quota_scope is not None and quota_scope != (
            resource.get("quota_policy") or {}
        ).get("scope_id"):
            raise ValueError("Observation quota scope does not match resource policy")
        availability = observation["availability"]
        if availability == "unknown" and requestable:
            availability = "requestable"
        return cls(
            version=observation["schema_version"],
            target=Target(
                provider_id=provider[0],
                plan_id=provider[1],
                resource_id=resource_id,
                account_ref=account.account_ref,
                device_kind=resource["kind"],
            ),
            observed_at=observation["observed_at"],
            valid_until=observation["valid_until"],
            eligibility=observation["eligibility"],
            availability=availability,
            queue=QueueEvidence.model_validate({**queue, "request_ref": None})
            if queue
            else None,
            quota_scope_id=quota_scope,
            host_memory_free_bytes=observation["host_memory_free_bytes"],
            device_memory_free_bytes=observation["device_memory_free_bytes"],
            device_memory_total_bytes=observation["device_memory_total_bytes"],
            remaining_seconds=observation["quota"]["remaining_seconds"],
            price_eur_per_hour=price["amount"]
            if price and price["currency"] == "EUR"
            else None,
        )


class Candidate(Contract):
    implementation: Implementation
    target: Target
    estimate: TimingEstimate | None = None
    estimate_workload: Workload | None = None
    account: Account | None = None
    observation: Observation | None = None
    qualified: bool = False
    host_required_bytes: Count | None = None
    device_required_bytes: Count | None = None
    unresolved_release: bool = False
    local_admission: tuple[Slug, ...] = ()


class PlacementPolicy(Contract):
    """Operator policy for a local simulation; no transport is available here."""

    as_of: AwareDatetime
    experimental_account: OpaqueId | None = None
    allow_local_fallback: bool = False
    deadline_ms: Annotated[int, Field(gt=0)] | None = None
    minimum_gain: Annotated[float, Field(ge=0, lt=1)] = 0.20
    compare_local_accelerators: bool = False


def has_comparable_measurements(estimate, as_of):
    return (
        estimate is not None
        and estimate.source == "measured-history"
        and estimate.samples >= 20
        and as_of - timedelta(days=30) <= estimate.observed_until <= as_of
    )


def _local_host_memory_reason(candidate, as_of):
    if candidate.host_required_bytes is None:
        return None
    observation = candidate.observation
    if (
        observation is None
        or observation.target != candidate.target
        or observation.source != "local-device-probe"
        or observation.host_memory_free_bytes is None
    ):
        return "host-memory-unknown"
    expiry = observation.observed_at + timedelta(minutes=15)
    if observation.valid_until is not None:
        expiry = min(expiry, observation.valid_until)
    if not observation.observed_at <= as_of < expiry:
        return "host-memory-unknown"
    if candidate.host_required_bytes > observation.host_memory_free_bytes:
        return "host-memory-insufficient"
    return None


def _external_reasons(candidate, workload, policy, estimate):
    account, observation, target = (
        candidate.account,
        candidate.observation,
        candidate.target,
    )
    reasons = []
    if (
        policy.experimental_account is None
        or policy.experimental_account != target.account_ref
    ):
        reasons.append("external-disabled")
    if workload.visibility not in ("public", "synthetic"):
        reasons.append("private-data")
    if account is None or (
        (account.account_ref, account.provider_id, account.plan_id)
        != (target.account_ref, target.provider_id, target.plan_id)
        or target.resource_id not in account.approved_resources
        or workload.capability not in account.permitted_capabilities
        or not account.interactive_approved
    ):
        reasons.append("account-not-approved")
    if candidate.unresolved_release:
        reasons.append("unresolved-release")
    if observation is None or observation.target != target:
        return (*reasons, "observation-missing-or-mismatched")
    expiry = observation.observed_at + timedelta(minutes=15)
    if observation.valid_until is not None:
        expiry = min(expiry, observation.valid_until)
    if not observation.observed_at <= policy.as_of < expiry:
        reasons.append("stale-observation")
    if observation.eligibility != "eligible":
        reasons.append("entitlement-" + observation.eligibility)
    if observation.availability not in ("requestable", "available"):
        reasons.append("availability-" + observation.availability)
    if observation.price_eur_per_hour != 0:
        reasons.append(
            "price-unknown"
            if observation.price_eur_per_hour is None
            else "budget-exceeded"
        )
    if observation.remaining_seconds is None:
        reasons.append("quota-unknown")
    elif observation.remaining_seconds == 0:
        reasons.append("quota-exhausted")
    if observation.queue is not None and observation.queue.state in (
        "queued",
        "cancel_requested",
    ):
        reasons.append("outstanding-provider-queue")
    if (
        candidate.host_required_bytes is None
        or observation.host_memory_free_bytes is None
    ):
        reasons.append("host-memory-unknown")
    elif candidate.host_required_bytes > observation.host_memory_free_bytes:
        reasons.append("host-memory-insufficient")
    if target.device_kind != "cpu":
        need, free = (
            candidate.device_required_bytes,
            observation.device_memory_free_bytes,
        )
        if need is None or free is None:
            reasons.append("device-memory-unknown")
        elif need > free:
            reasons.append("device-memory-insufficient")
    if estimate is None:
        reasons.append("comparable-timing-missing")
    elif (
        observation.remaining_seconds
        and estimate.p95_ms > min(1800, observation.remaining_seconds) * 1000
    ):
        reasons.append("session-or-quota-too-short")
    return tuple(reasons)


def decide(
    workload: Workload, candidates: tuple[Candidate, ...], policy: PlacementPolicy
) -> RoutingDecision:
    if len(candidates) > 32:
        raise ValueError("Too many placement candidates")
    alternatives = []
    for candidate in candidates:
        implementation = candidate.implementation
        estimate = (
            candidate.estimate if candidate.estimate_workload == workload else None
        )
        if estimate is not None and not (
            estimate.observed_until <= policy.as_of
            and policy.as_of - estimate.observed_until <= timedelta(days=30)
        ):
            estimate = None
        reasons = list(candidate.local_admission)
        if implementation.capability != workload.capability:
            reasons.append("capability-mismatch")
        if candidate.target.device_kind != implementation.device_kind:
            reasons.append("device-incompatible")
        for field in ("semantics", "precision", "representation"):
            if getattr(workload, field) is not None and getattr(
                implementation, field
            ) != getattr(workload, field):
                reasons.append(field + "-mismatch")
        if not candidate.qualified:
            reasons.append("implementation-unqualified")
        if candidate.target.external:
            reasons.extend(_external_reasons(candidate, workload, policy, estimate))
            if implementation.semantics is None or implementation.precision is None:
                reasons.append("equivalence-unknown")
        elif reason := _local_host_memory_reason(candidate, policy.as_of):
            reasons.append(reason)
        if policy.deadline_ms is not None:
            if estimate is None:
                reasons.append("deadline-unknown")
            elif estimate.p95_ms > policy.deadline_ms:
                reasons.append("deadline-exceeded")
        observation = candidate.observation
        evidence = (
            observation
            if observation is not None and observation.target == candidate.target
            else None
        )
        alternatives.append(
            Alternative(
                implementation=implementation,
                target=candidate.target,
                estimate=estimate,
                reasons=tuple(reasons),
                evidence_observed_at=evidence.observed_at if evidence else None,
                availability=evidence.availability if evidence else None,
                queue=evidence.queue if evidence else None,
                quota_scope_id=evidence.quota_scope_id if evidence else None,
                fixture_quota_remaining_seconds=evidence.remaining_seconds
                if evidence
                else None,
            )
        )

    local = [
        i
        for i, option in enumerate(alternatives)
        if not option.reasons and not option.target.external
    ]
    remote = [
        i
        for i, option in enumerate(alternatives)
        if not option.reasons and option.target.external
    ]
    # Catalogue order is the existing deterministic local priority, including when evidence is absent.
    selected = local[0] if local else None
    rationale = "local-catalogue-priority" if local else "no-admissible-placement"
    if policy.compare_local_accelerators and selected is not None:
        baseline = alternatives[selected].estimate
        if has_comparable_measurements(baseline, policy.as_of):
            qualified = [
                i
                for i in local
                if alternatives[i].target.device_kind != "cpu"
                and alternatives[i].availability == "available"
                and candidates[i].observation.source == "local-device-probe"
                and has_comparable_measurements(alternatives[i].estimate, policy.as_of)
                and alternatives[i].estimate.p95_ms
                <= baseline.p95_ms * (1 - policy.minimum_gain)
                and alternatives[i].estimate.p95_ms < baseline.p95_ms
            ]
            if qualified:
                selected = min(qualified, key=lambda i: alternatives[i].estimate.p95_ms)
                rationale = "measured-local-accelerator-gain"
    if remote:
        best = min(
            remote,
            key=lambda i: (
                alternatives[i].estimate.p95_ms,
                alternatives[i].target.resource_id,
                alternatives[i].implementation.implementation_id,
            ),
        )
        baseline = alternatives[selected].estimate if selected is not None else None
        if selected is None or (
            baseline is not None
            and alternatives[best].estimate.p95_ms
            < baseline.p95_ms * (1 - policy.minimum_gain)
        ):
            selected, rationale = best, "synthetic-external-placement"
    return RoutingDecision(
        alternatives=tuple(alternatives), selected_index=selected, rationale=rationale
    )


def fallback(decision: RoutingDecision, policy: PlacementPolicy) -> Alternative | None:
    """Return an exact already-admitted local alternative, with explicit policy."""
    chosen = decision.selection
    if not policy.allow_local_fallback or chosen is None or not chosen.target.external:
        return None
    for option in decision.alternatives:
        if (
            not option.target.external
            and not option.reasons
            and all(
                getattr(chosen.implementation, key) is not None
                and getattr(chosen.implementation, key)
                == getattr(option.implementation, key)
                for key in ("semantics", "precision")
            )
            and chosen.implementation.representation
            == option.implementation.representation
        ):
            return option
    return None
