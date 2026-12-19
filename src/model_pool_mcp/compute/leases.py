"""Transport-free decisions for a completed task on an owned synthetic lease."""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, model_validator

from .contracts import (
    Alternative,
    Contract,
    Count,
    Implementation,
    LeaseDecision,
    OpaqueId,
    Target,
    Workload,
)
from .credits import USABLE_CENTS

MAX_TASKS = 16
MAX_LEASE_MS = 1_800_000
Duration = Annotated[int, Field(gt=0, le=MAX_LEASE_MS, strict=True)]


class LeasePolicy(Contract):
    """Bounds and covered cost for one exact resource and implementation."""

    version: Literal["1.0.0"] = "1.0.0"
    target: Target
    implementation: Implementation
    observed_at: AwareDatetime
    valid_until: AwareDatetime
    max_lease_ms: Duration
    cleanup_ms: Duration
    batch: bool = False
    max_idle_ms: Annotated[int, Field(ge=0, le=60_000, strict=True)] = 0
    remaining_covered_microusd: Count | None = None
    max_microusd_per_second: Count | None = None

    @model_validator(mode="after")
    def check_bounds(self):
        if not (
            self.observed_at
            < self.valid_until
            <= self.observed_at + timedelta(minutes=15)
            and self.cleanup_ms < self.max_lease_ms
        ):
            raise ValueError("Invalid lease evidence lifetime or cleanup budget")
        # Idle retention is only studied for local workers and Modal Starter.
        if self.max_idle_ms and (
            self.target.external
            and (self.target.provider_id, self.target.plan_id) != ("modal", "starter")
        ):
            raise ValueError("This provider has no supported idle retention study")
        return self


class LeaseJob(Contract):
    """Already-admitted fixture with a bounded estimate for a reused resource."""

    job_id: OpaqueId
    workload: Workload
    option: Alternative
    ready_at: AwareDatetime
    deadline: AwareDatetime
    warm_ms: Duration

    @model_validator(mode="after")
    def check_window(self):
        if self.ready_at >= self.deadline:
            raise ValueError("The readiness time must precede the deadline")
        return self


def choose_reuse(
    policy: LeasePolicy,
    *,
    assigned_at: datetime,
    completed_at: datetime,
    now: datetime,
    jobs: tuple[LeaseJob, ...],
    warm_candidate: LeaseJob | None = None,
    blockers: tuple[str, ...] = (),
    after_idle: bool = False,
) -> LeaseDecision:
    """Recommend one successor, briefly hold for a forecast, or release.

    Jobs are considered at a safe boundary, after persistence of the previous
    result. A forecast is only a reason to wait and is never executed as a job.
    """
    if len(jobs) > MAX_TASKS or len({job.job_id for job in jobs}) != len(jobs):
        raise ValueError("Invalid lease queue")
    if not assigned_at <= completed_at <= now:
        raise ValueError("Invalid lease timestamps")
    if blockers:
        return LeaseDecision(reason=blockers[0])
    if not policy.observed_at <= now < policy.valid_until:
        return LeaseDecision(reason="stale-lease-evidence")
    if policy.implementation.revision is None:
        return LeaseDecision(reason="unknown-implementation-revision")
    budget, rate = policy.remaining_covered_microusd, policy.max_microusd_per_second
    if budget is None or rate is None:
        return LeaseDecision(reason="unknown-lease-cost")
    modal_starter = (policy.target.provider_id, policy.target.plan_id) == (
        "modal",
        "starter",
    )
    if (not modal_starter and rate) or (
        modal_starter and budget > USABLE_CENTS * 10_000
    ):
        return LeaseDecision(reason="lease-cost-uncovered")
    deadline = min(
        assigned_at + timedelta(milliseconds=policy.max_lease_ms), policy.valid_until
    )
    idle_expires = min(
        completed_at + timedelta(milliseconds=policy.max_idle_ms), deadline
    )
    if now + timedelta(milliseconds=policy.cleanup_ms) >= deadline:
        return LeaseDecision(reason="lease-deadline")
    if after_idle and now >= idle_expires:
        return LeaseDecision(reason="idle-expired")

    def evaluate(job, *, wait):
        option = job.option
        if (
            (option.target, option.implementation)
            != (policy.target, policy.implementation)
            or option.reasons
            or job.workload.visibility != "synthetic"
            or option.implementation.capability != job.workload.capability
            or any(
                getattr(job.workload, name) is not None
                and getattr(job.workload, name) != getattr(option.implementation, name)
                for name in ("semantics", "precision", "representation")
            )
        ):
            return LeaseDecision(reason="successor-incompatible")
        estimate = option.estimate
        if (
            estimate is None
            or estimate.source != "synthetic"
            or not now - timedelta(days=30) <= estimate.observed_until <= now
        ):
            return LeaseDecision(reason="missing-comparable-lease-timing")
        if option.target.external and (
            option.evidence_observed_at is None
            or not now - timedelta(minutes=15) <= option.evidence_observed_at <= now
            or option.fixture_quota_remaining_seconds is None
            or option.availability not in ("available", "requestable")
        ):
            return LeaseDecision(reason="external-lease-evidence-missing")
        start = job.ready_at if wait else now
        idle = ((start - now) // timedelta(microseconds=1) + 999) // 1000
        saved = int(estimate.p95_ms) - job.warm_ms - idle
        if saved <= 0:
            return LeaseDecision(reason="reuse-no-latency-benefit")
        finish = start + timedelta(milliseconds=job.warm_ms)
        release = finish + timedelta(milliseconds=policy.cleanup_ms)
        if (
            finish > job.deadline
            or release > deadline
            or (
                option.target.external
                and release
                > option.evidence_observed_at
                + timedelta(seconds=min(900, option.fixture_quota_remaining_seconds))
            )
        ):
            return LeaseDecision(reason="successor-deadline-or-quota")
        covered_microseconds = (release - now) // timedelta(microseconds=1)
        reserved = (covered_microseconds * rate + 999_999) // 1_000_000
        if reserved > budget:
            return LeaseDecision(reason="covered-budget-insufficient")
        return LeaseDecision(
            mode="adaptive-warm" if wait else "batch",
            reason="forecast-benefit" if wait else "ready-successor-benefit",
            successor_job_id=job.job_id,
            estimated_saved_ms=saved,
            estimated_reserve_microusd=reserved,
            idle_until=min(idle_expires, job.ready_at) if wait else None,
        )

    ready = sorted(
        (job for job in jobs if job.ready_at <= now),
        key=lambda job: (job.deadline, job.ready_at, job.job_id),
    )
    if ready and policy.batch:
        rejected = []
        for job in ready:
            decision = evaluate(job, wait=False)
            if decision.mode == "batch":
                return decision
            rejected.append(decision)
        return rejected[0]
    if (
        not ready
        and warm_candidate is not None
        and now < warm_candidate.ready_at < idle_expires
    ):
        return evaluate(warm_candidate, wait=True)
    return LeaseDecision(reason="no-eligible-ready-work")
