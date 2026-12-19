"""Causal, single-slot study of the existing placement and lease policies."""

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import timedelta
from itertools import pairwise
from random import Random
from statistics import median_low
from uuid import uuid4

from model_pool_mcp.compute.capacity import percentile
from model_pool_mcp.compute.contracts import (
    LOCAL_CPU,
    Implementation,
    LeaseTask,
    Receipt,
    Target,
    TimingEstimate,
    Workload,
)
from model_pool_mcp.compute.leases import MAX_TASKS, LeaseJob, LeasePolicy, choose_reuse
from model_pool_mcp.compute.placement import Job, Slot, compare
from model_pool_mcp.compute.routing import (
    Account,
    Candidate,
    Observation,
    PlacementPolicy,
    decide,
)
from scripts.lease_replay import MS, ORIGIN

SEED = 18
FIXTURE_VERSION = "causal-lease-v1"
TTL_MS = 5_000
LEASE_MS = 25_000
COST_LIMIT_MICROUSD = 60_000
RATE_MICROUSD_S = 230
ACCOUNT = "a" * 32
MODES = ("local", "ephemeral", "batch", "adaptive-warm", "automatic")


@dataclass(frozen=True)
class Phases:
    queue: int
    initialization: int
    transfer: int
    compute: int
    cleanup: int

    @property
    def warm_ms(self):
        return self.transfer + self.compute

    @property
    def result_ms(self):
        return self.queue + self.initialization + self.warm_ms


@dataclass(frozen=True)
class Profile:
    capability: str
    cpu_ms: int
    rtx_ms: int | None
    remote: Phases
    deadline_ms: int = 25_000
    requires_remote_memory: bool = False


PROFILES = {
    "matrix": Profile(
        "matrix-multiply", 19_380, 10_410, Phases(800, 4_700, 500, 2_000, 500)
    ),
    "classifier": Profile("classify", 2_869, None, Phases(2_000, 7_000, 500, 350, 600)),
    "long-e5": Profile("embed", 5_236, 2_960, Phases(1_500, 6_400, 900, 1_000, 1_000)),
    "vram-capacity": Profile(
        "matrix-multiply",
        19_380,
        10_410,
        Phases(800, 4_700, 500, 2_000, 500),
        deadline_ms=20_000,
        requires_remote_memory=True,
    ),
}


@dataclass(frozen=True)
class Arrival:
    sequence: int
    at_ms: int
    revision: str = "v1"
    cancel_ms: int | None = None

    @property
    def id(self):
        return f"{self.sequence:032x}"


@dataclass(frozen=True)
class Scenario:
    name: str
    shape: str = "periodic"
    workload: str = "matrix"
    rtx: str = "suspended"
    provider: str = "modal"
    gap_jitter_ms: int = 400
    phase_jitter: int = 12
    no_history: bool = False
    stale: bool = False
    unknown_quota: bool = False
    unknown_cost: bool = False
    unresolved_release: bool = False
    reserved_microusd: int = 0


SCENARIOS = (
    Scenario("periodic-low-error"),
    Scenario("periodic-high-error", gap_jitter_ms=4_000, phase_jitter=35),
    Scenario("sparse", shape="sparse"),
    Scenario("bursty", shape="burst"),
    Scenario("sustained-queue", shape="sustained"),
    Scenario("abrupt-shift", shape="shift", gap_jitter_ms=300),
    Scenario("cold-start", no_history=True),
    Scenario("mixed-successors", shape="mixed"),
    Scenario("classifier-control", workload="classifier", rtx="busy"),
    Scenario("long-e5-active", workload="long-e5", rtx="active"),
    Scenario("long-e5-suspended", workload="long-e5"),
    Scenario("remote-only-vram", workload="vram-capacity", rtx="low-memory"),
    Scenario("colab-no-idle", provider="google-colab"),
    Scenario("kaggle-no-idle", provider="kaggle"),
    Scenario("stale-entitlement", stale=True),
    Scenario("unknown-quota", unknown_quota=True),
    Scenario("unknown-price", unknown_cost=True),
    Scenario("credit-already-reserved", reserved_microusd=COST_LIMIT_MICROUSD),
    Scenario("unresolved-release", unresolved_release=True),
)


def arrivals(scenario):
    """Held-out traffic, independent from calibration and actual phase delays."""
    rng = Random(SEED + 1)
    clock = 0
    for sequence in range(1, 25):
        cancel = (
            clock + 1_300 if scenario.shape == "mixed" and sequence % 6 == 0 else None
        )
        revision = "v2" if scenario.shape == "mixed" and sequence % 4 == 0 else "v1"
        yield Arrival(sequence, clock, revision, cancel)
        if scenario.shape == "sparse":
            gap = 30_000
        elif scenario.shape == "burst":
            gap = 0 if sequence % 4 else 20_000
        elif scenario.shape == "sustained":
            gap = 1_000
        elif scenario.shape == "shift" and sequence >= 7:
            gap = 24_000
        else:
            gap = 11_000
        clock += max(
            0, gap + rng.randint(-scenario.gap_jitter_ms, scenario.gap_jitter_ms)
        )


def calibrate(scenario):
    if scenario.no_history:
        return ()
    rng = Random(SEED)
    return tuple(
        11_000 + rng.randint(-scenario.gap_jitter_ms, scenario.gap_jitter_ms)
        for _ in range(12)
    )


def predict(calibration, observed, now, guarded):
    """Only receives completed inter-arrival gaps and a past calibration window."""
    if not observed:
        return None, "forecast-no-history"
    observed_times = [item.at_ms for item in observed]
    gaps = (*calibration, *(b - a for a, b in pairwise(observed_times)))
    if len(gaps) < 3:
        return None, "forecast-no-history"
    recent = gaps[-5:]
    interval = median_low(recent)
    if guarded and (
        len(gaps) < 8
        or max(abs(gap - interval) for gap in recent) > 1_400
        or (calibration and abs(interval - median_low(calibration)) > 1_800)
    ):
        return None, "forecast-low-confidence"
    horizon = percentile(recent, 0.8) if guarded else interval
    prediction = observed_times[-1] + horizon
    if not now < prediction < now + TTL_MS:
        return None, "forecast-outside-ttl"
    return prediction, None


def phase_samples(scenario, profile, jobs):
    """Realized times are generated once per job and kept outside policy input."""
    rng = Random(SEED + 2)
    for job in jobs:
        # A common shock models correlation, with independent residuals per phase.
        joint = rng.randint(-scenario.phase_jitter, scenario.phase_jitter)
        yield (
            job.id,
            Phases(
                *(
                    max(1, value * (100 + joint + rng.randint(-10, 10)) // 100)
                    for value in asdict(profile.remote).values()
                )
            ),
        )


def _workload(scenario, profile):
    return Workload(
        capability=profile.capability,
        workload_class=scenario.workload,
        size=16 if scenario.workload == "long-e5" else 4096,
        unit="items",
        precision="fp32",
        semantics="fixture-v1",
        visibility="synthetic",
    )


def _placement(scenario, profile, job, now, *, remote, blocked, remaining, held=False):
    target = Target(
        provider_id=scenario.provider,
        plan_id="starter" if scenario.provider == "modal" else "free",
        resource_id="nvidia-t4",
        device_kind="gpu",
        account_ref=ACCOUNT,
    )
    gpu = Target(
        provider_id="local", plan_id="host", resource_id="cuda", device_kind="gpu"
    )
    clock = ORIGIN + now * MS
    workload = _workload(scenario, profile)

    def candidate(resource, duration, *, observed_samples=0, **fields):
        return Candidate(
            implementation=Implementation(
                implementation_id=f"fixture.{workload.capability}.{resource.device_kind}",
                revision=job.revision,
                capability=workload.capability,
                engine="fixture",
                device_kind=resource.device_kind,
                semantics=workload.semantics,
                precision=workload.precision,
            ),
            target=resource,
            qualified=True,
            estimate_workload=workload,
            estimate=TimingEstimate(
                source="measured-history" if observed_samples else "synthetic",
                p50_ms=duration,
                p95_ms=duration,
                samples=observed_samples or 1,
                observed_from=ORIGIN - timedelta(days=2),
                observed_until=ORIGIN - timedelta(days=1),
            ),
            **fields,
        )

    candidates = [
        candidate(
            LOCAL_CPU,
            profile.cpu_ms,
            observed_samples=20 if scenario.workload == "long-e5" else 3,
            local_admission=("host-memory-insufficient",)
            if profile.requires_remote_memory
            else (),
        ),
    ]
    if profile.rtx_ms is not None:
        admission = {
            "busy": ("device-contended",),
            "suspended": ("device-suspended",),
            "low-memory": ("device-memory-insufficient",),
            "active": (),
        }[scenario.rtx]
        candidates.append(
            candidate(
                gpu,
                profile.rtx_ms,
                observed_samples=20 if scenario.workload == "long-e5" else 3,
                local_admission=admission,
                observation=Observation(
                    target=gpu,
                    source="local-device-probe",
                    observed_at=clock,
                    eligibility="eligible",
                    availability="available",
                ),
            )
        )
    rate = RATE_MICROUSD_S if scenario.provider == "modal" else 0
    # Reserve the complete maximum funded lease before dispatch.
    budget_reasons = (
        ("covered-budget-insufficient",)
        if not held and remaining * 1000 < rate * LEASE_MS
        else ()
    )
    candidates.append(
        candidate(
            target,
            profile.remote.result_ms,
            account=Account(
                account_ref=ACCOUNT,
                provider_id=target.provider_id,
                plan_id=target.plan_id,
                approved_resources={target.resource_id},
                permitted_capabilities={profile.capability},
                interactive_approved=True,
            ),
            host_required_bytes=2**20,
            device_required_bytes=(10 if profile.requires_remote_memory else 4) * 2**30,
            unresolved_release=blocked,
            local_admission=budget_reasons,
            observation=Observation(
                target=target,
                observed_at=clock - timedelta(minutes=16) if scenario.stale else clock,
                eligibility="eligible",
                availability="available",
                host_memory_free_bytes=16 * 2**30,
                device_memory_free_bytes=14 * 2**30,
                remaining_seconds=None if scenario.unknown_quota else 60,
                price_eur_per_hour=None if scenario.unknown_cost else 0,
            ),
        )
    )
    return workload, decide(
        workload,
        tuple(candidates),
        PlacementPolicy(
            as_of=clock,
            experimental_account=ACCOUNT if remote else None,
            compare_local_accelerators=True,
            deadline_ms=None if held else max(1, job.at_ms + profile.deadline_ms - now),
        ),
    )


def _lease_boundary(
    scenario,
    profile,
    waiting,
    observed,
    calibration,
    mode,
    option,
    assigned,
    completed,
    now,
    remaining,
    *,
    after_idle=False,
):
    clock = ORIGIN + now * MS
    allow_idle = mode in ("adaptive-warm", "automatic") and scenario.provider == "modal"
    policy = LeasePolicy(
        target=option.target,
        implementation=option.implementation,
        observed_at=option.evidence_observed_at,
        valid_until=option.evidence_observed_at + timedelta(seconds=60),
        max_lease_ms=LEASE_MS,
        cleanup_ms=2 * profile.remote.cleanup,
        batch=mode != "ephemeral",
        max_idle_ms=TTL_MS if allow_idle else 0,
        remaining_covered_microusd=remaining,
        max_microusd_per_second=RATE_MICROUSD_S if scenario.provider == "modal" else 0,
    )

    def lease_job(item):
        workload, placement = _placement(
            scenario,
            profile,
            item,
            now,
            remote=True,
            blocked=False,
            remaining=remaining,
            held=True,
        )
        return LeaseJob(
            job_id=item.id,
            workload=workload,
            option=placement.alternatives[-1],
            ready_at=ORIGIN + item.at_ms * MS,
            deadline=ORIGIN + (item.at_ms + profile.deadline_ms) * MS,
            warm_ms=profile.remote.warm_ms,
        )

    forecast, reason = None, None
    if allow_idle and not waiting and not after_idle:
        expected, reason = predict(calibration, observed, now, mode == "automatic")
        if expected is not None:
            forecast = lease_job(Arrival(0, expected, option.implementation.revision))
    decision = choose_reuse(
        policy,
        assigned_at=ORIGIN + assigned * MS,
        completed_at=ORIGIN + completed * MS,
        now=clock,
        jobs=tuple(lease_job(item) for item in waiting[:MAX_TASKS]),
        warm_candidate=forecast,
        after_idle=after_idle,
    )
    return decision, reason


def _persist_replay(
    ledger, jobs, workload, deadline_ms, results, placement_by_job, leases
):
    """Project the mock timeline into ordinary synthetic receipts."""
    identifiers = {item.id: uuid4().hex for item in jobs}
    request_ids = {item.id: uuid4().hex for item in jobs}
    device_refs = {}
    grouped = set()

    def timestamp(value):
        return ORIGIN + value * MS

    def save(item, *, assignment=None, group=()):
        record = results[item.id]
        selected = placement_by_job.get(item.id)
        stamp = timestamp(record["finished_ms"])
        fields = {}
        if assignment is not None:
            target, assigned, release_requested, released = assignment
            fields = {
                "target": target,
                "assignment_id": uuid4().hex,
                "device_refs": (
                    device_refs.setdefault(target.resource_id, uuid4().hex),
                )
                if target.device_kind != "cpu"
                else (),
                "owned": True,
                "assigned_at": timestamp(assigned),
                "execution_started_at": timestamp(record["started_ms"]),
                "allocation_requested_at": timestamp(
                    record.get("allocation_ms", assigned)
                ),
                "release_requested_at": timestamp(release_requested),
                "released_at": timestamp(released) if released is not None else None,
                "release_status": "confirmed" if released is not None else "unknown",
                "teardown_ms": released - release_requested
                if released is not None
                else None,
            }
        successors, reuse = group if group else ((), ())
        if reuse:
            fields["lease_primary_completed_at"] = stamp
            fields["lease_decisions"] = tuple(
                decision.model_copy(
                    update={
                        "successor_job_id": identifiers.get(
                            decision.successor_job_id,
                            "0" * 32,
                        )
                    }
                )
                if decision.successor_job_id
                else decision
                for decision in reuse
            )
            fields["lease_tasks"] = tuple(
                LeaseTask(
                    request_id=request_ids[job.id],
                    operation_index=0,
                    job_id=identifiers[job.id],
                    attempt_id=uuid4().hex,
                    workload=workload,
                    ready_at=timestamp(job.at_ms),
                    deadline=timestamp(job.at_ms + deadline_ms),
                    started_at=timestamp(results[job.id]["started_ms"]),
                    ended_at=timestamp(results[job.id]["finished_ms"]),
                    outcome=results[job.id]["outcome"],
                )
                for job in successors
            )
        deferred = record["outcome"] == "deferred"
        row = Receipt(
            source="synthetic",
            request_id=request_ids[item.id],
            job_id=identifiers[item.id],
            attempt_id=uuid4().hex,
            operation_index=0,
            workload=workload,
            decision=selected,
            created_at=timestamp(item.at_ms),
            state="final",
            outcome="rejected" if deferred else record["outcome"],
            error_code="simulation-deferred" if deferred else None,
            ended_at=stamp,
            elapsed_ms=record["latency_ms"],
            **fields,
        )
        if not ledger.save(row):
            raise RuntimeError("The synthetic replay receipt was not saved")

    for members, decisions, assignment in leases:
        primary, *successors = members
        save(primary, assignment=assignment, group=(successors, decisions))
        grouped.update(job.id for job in members)
    for item in jobs:
        if item.id in grouped:
            continue
        record = results[item.id]
        placement = placement_by_job.get(item.id)
        assignment = None
        if record["target"] == "local":
            assignment = (
                placement.selection.target,
                record["started_ms"],
                record["finished_ms"],
                record["finished_ms"],
            )
        save(item, assignment=assignment)


def evaluate(scenario, mode, jobs=None, *, ledger=None):
    """One serialized compute slot. The dispatcher sees arrivals only at its clock."""
    profile = PROFILES[scenario.workload]
    jobs = tuple(arrivals(scenario) if jobs is None else jobs)
    realized = dict(phase_samples(scenario, profile, jobs))
    calibration = calibrate(scenario)
    pending = {item.id: item for item in jobs}
    now = cost = reserved = allocations = allocated = idle = active = useful = (
        false_idle
    ) = 0
    blocked = False
    results, decisions, holds, verified_intervals = {}, [], [], []
    placement_by_job, leases = {}, []
    forecast_misses = 0
    lease_overruns = 0
    placements = Counter()
    rate = RATE_MICROUSD_S if scenario.provider == "modal" else 0

    def ready():
        return tuple(
            item
            for item in pending.values()
            if item.at_ms <= now
            and (item.cancel_ms is None or now < item.cancel_ms)
            and now < item.at_ms + profile.deadline_ms
        )

    def record(item, status, *, cold=None, target=None, started=None):
        pending.pop(item.id)
        results[item.id] = {
            "outcome": status,
            "cold": cold,
            "target": target,
            "started_ms": started,
            "finished_ms": now,
            "latency_ms": now - item.at_ms if status == "completed" else None,
        }

    def run(item, duration, compute, *, target, cold, limit):
        nonlocal now, active, useful
        started = now
        finish = now + duration
        end = min(finish, limit, item.at_ms + profile.deadline_ms)
        status = "completed" if end == finish else "timeout"
        if item.cancel_ms is not None and item.cancel_ms <= end:
            end, status = item.cancel_ms, "cancelled"
        if target != "local":
            active += max(0, end - (finish - compute))
            if status == "completed":
                useful += compute
        now = end
        record(item, status, cold=cold, target=target, started=started)
        return status

    while pending:
        now = max(now, min(item.at_ms for item in pending.values()))
        for item in tuple(pending.values()):
            if item.cancel_ms is not None and item.cancel_ms <= now:
                record(item, "cancelled")
            elif item.at_ms + profile.deadline_ms <= now:
                record(item, "timeout")
        waiting = ready()
        if not waiting:
            continue
        item = waiting[0]
        remaining = COST_LIMIT_MICROUSD - scenario.reserved_microusd - cost - reserved
        _, placement = _placement(
            scenario,
            profile,
            item,
            now,
            remote=mode != "local",
            blocked=blocked,
            remaining=remaining,
        )
        selected = placement.selection
        placement_by_job[item.id] = placement
        decisions.append(
            {
                "at_ms": now,
                "job": item.id,
                "stage": "placement",
                "reason": placement.rationale,
                "target": selected.target.resource_id if selected else None,
                "alternatives": {
                    alt.target.resource_id + "/" + alt.target.provider_id: alt.reasons
                    for alt in placement.alternatives
                },
            }
        )
        if selected is None:
            record(item, "deferred")
            continue
        placements[f"{selected.target.provider_id}/{selected.target.resource_id}"] += 1
        if not selected.target.external:
            run(
                item,
                int(selected.estimate.p95_ms),
                0,
                target="local",
                cold=None,
                limit=now + LEASE_MS,
            )
            continue

        measured = realized[item.id]
        requested = now
        assignment_time = min(now + measured.queue, item.at_ms + profile.deadline_ms)
        if item.cancel_ms is not None and item.cancel_ms <= assignment_time:
            now = item.cancel_ms
            record(item, "cancelled")
            continue
        now = assignment_time
        if now >= item.at_ms + profile.deadline_ms:
            record(item, "timeout")
            continue
        assigned = now
        allocations += 1
        reserve_cleanup = 2 * profile.remote.cleanup
        limit = assigned + LEASE_MS - reserve_cleanup
        status = run(
            item,
            measured.result_ms - measured.queue,
            measured.compute,
            target=scenario.provider,
            cold=True,
            limit=limit,
        )
        results[item.id]["allocation_ms"] = requested
        members, reuse_decisions = [item], []
        cleanup = measured.cleanup
        blocked = scenario.unresolved_release
        while status == "completed" and not blocked:
            completed = now
            prior_cost = ((now - assigned) * rate + 999) // 1000
            decision, reason = _lease_boundary(
                scenario,
                profile,
                ready(),
                tuple(
                    item
                    for item in jobs
                    if item.at_ms <= now
                    and item.revision == selected.implementation.revision
                ),
                calibration,
                mode,
                selected,
                assigned,
                completed,
                now,
                remaining - prior_cost,
            )
            decisions.append(
                {
                    "at_ms": now,
                    "stage": "lease",
                    **decision.model_dump(mode="json"),
                    "forecast_reason": reason,
                }
            )
            reuse_decisions.append(
                decision.model_copy(update={"reason": reason})
                if reason and decision.reason == "no-eligible-ready-work"
                else decision
            )
            if decision.mode == "adaptive-warm":
                predicted = (decision.idle_until - ORIGIN) // MS
                # Advance to the next event only after the policy commits to holding.
                arrivals_during_hold = [
                    item.at_ms
                    for item in pending.values()
                    if now < item.at_ms <= predicted
                ]
                now = min(arrivals_during_hold, default=predicted)
                idle += now - completed
                decision, _ = _lease_boundary(
                    scenario,
                    profile,
                    ready(),
                    (),
                    calibration,
                    mode,
                    selected,
                    assigned,
                    completed,
                    now,
                    remaining - ((now - assigned) * rate + 999) // 1000,
                    after_idle=True,
                )
                decisions.append(
                    {"at_ms": now, "stage": "wake", **decision.model_dump(mode="json")}
                )
                reuse_decisions.append(decision)
                used = decision.mode == "batch"
                holds.append(
                    (completed, predicted, selected.implementation.revision, used)
                )
                if not used:
                    false_idle += now - completed
                    forecast_misses += 1
            if decision.mode != "batch":
                break
            item = pending[decision.successor_job_id]
            members.append(item)
            measured = realized[item.id]
            status = run(
                item,
                measured.warm_ms,
                measured.compute,
                target=scenario.provider,
                cold=False,
                limit=limit,
            )
        release_requested = now
        now += cleanup
        leases.append(
            (
                members,
                reuse_decisions,
                (
                    selected.target,
                    assigned,
                    release_requested,
                    None if blocked else now,
                ),
            )
        )
        duration = now - assigned
        lease_overruns += duration > LEASE_MS
        if blocked:
            reserved += (LEASE_MS * rate + 999) // 1000
            decisions.append(
                {"at_ms": now, "stage": "release", "reason": "unresolved-release"}
            )
        else:
            allocated += duration
            cost += (duration * rate + 999) // 1000
            verified_intervals.append(duration)
            decisions.append(
                {
                    "at_ms": now,
                    "stage": "release",
                    "reason": "simulated-confirmed-release",
                }
            )

    outcomes = Counter(result["outcome"] for result in results.values())
    latency = [
        result["latency_ms"]
        for result in results.values()
        if result["latency_ms"] is not None
    ]
    # Match each past forecast to actual arrivals only after every decision.
    forecast_errors = []
    for boundary, predicted, revision, used in holds:
        actual = next(
            (
                job.at_ms
                for job in jobs
                if job.at_ms > boundary and job.revision == revision
            ),
            None,
        )
        forecast_errors.append(
            {
                "expected_ms": predicted,
                "actual_ms": actual,
                "error_ms": actual - predicted if actual is not None else None,
                "reused": used,
            }
        )
    remote_completions = sum(
        result["outcome"] == "completed" and result["target"] == scenario.provider
        for result in results.values()
    )
    if ledger is not None:
        _persist_replay(
            ledger,
            jobs,
            _workload(scenario, profile),
            profile.deadline_ms,
            results,
            placement_by_job,
            leases,
        )
    return {
        "outcomes": outcomes,
        "placements": placements,
        "p50_ms": percentile(latency, 0.50) if latency else None,
        "p95_ms": percentile(latency, 0.95) if len(latency) >= 20 else None,
        "clean_samples": len(latency),
        "allocations": allocations,
        "allocated_ms": allocated,
        "confirmed_allocation_to_release_ms": verified_intervals,
        "unresolved_allocations": allocations - len(verified_intervals),
        "active_remote_ms": active,
        "useful_remote_ms": useful,
        "idle_ms": idle,
        "false_hold_idle_ms": false_idle,
        "unfulfilled_forecasts": forecast_misses,
        "forecast_errors": forecast_errors,
        "elapsed_through_cleanup_ms": now,
        "throughput_per_minute": len(latency) * 60_000 / now if now else 0,
        "estimated_microusd": cost,
        "unresolved_reserved_microusd": reserved,
        "estimated_microusd_per_remote_completion": cost / remote_completions
        if remote_completions and not reserved
        else None,
        "policy_violations": {
            "uncovered_cost": max(
                0, cost + reserved + scenario.reserved_microusd - COST_LIMIT_MICROUSD
            ),
            "prohibited_idle_ms": idle if scenario.provider != "modal" else 0,
            "lease_overruns": lease_overruns,
        },
        "results": results,
        "decisions": decisions,
    }


def compare_to_baseline(baseline, policy):
    pairs = [
        (left, right)
        for key, left in baseline["results"].items()
        if left["outcome"] == "completed"
        and (right := policy["results"][key])["outcome"] == "completed"
    ]
    before = (
        percentile([left["latency_ms"] for left, _ in pairs], 0.95)
        if len(pairs) >= 20
        else None
    )
    after = (
        percentile([right["latency_ms"] for _, right in pairs], 0.95)
        if len(pairs) >= 20
        else None
    )
    return {
        "samples": len(pairs),
        "baseline_p95_ms": before,
        "policy_p95_ms": after,
        "passes_synthetic_latency_screen": (
            after <= 0.80 * before
            and policy["clean_samples"] >= baseline["clean_samples"]
        )
        if before is not None
        else None,
        "cold_starts_avoided": sum(
            left["cold"] is True and right["cold"] is False for left, right in pairs
        ),
        "extra_cold_starts": sum(
            left["cold"] is False and right["cold"] is True for left, right in pairs
        ),
        "allocated_delta_ms": policy["allocated_ms"] - baseline["allocated_ms"],
    }


def simultaneous_capacity():
    """Keep 6 GiB resident and 1 GiB reserved on an 8 GiB local RTX."""
    gib = 2**30
    slots = [Slot("rtx", "host", 0, 10, gib), Slot("t4", "account", 0, 10, 14 * gib)]
    jobs = [
        Job("light", 2, 10, gib, {"rtx": 4, "t4": 8}),
        Job("large", 3, 10, 10 * gib, {"rtx": 8, "t4": 8}),
        Job("overflow", 1, 10, 10 * gib, {"t4": 8}),
    ]
    return {
        "target": "one large and one light independent result by 10 seconds",
        "eligible_device_memory_gib": {"rtx": 1, "t4": 14},
        "covered_ceiling_microusd": 10 * RATE_MICROUSD_S,
        **compare(jobs, slots, {"host": 10, "account": 10}),
    }


def study():
    cases = {}
    for scenario in SCENARIOS:
        runs = {mode: evaluate(scenario, mode) for mode in MODES}
        for mode in ("adaptive-warm", "automatic"):
            pairs = {
                other: compare_to_baseline(runs[other], runs[mode])
                for other in ("batch", "ephemeral", "local")
            }
            best = min(
                (
                    other
                    for other in pairs
                    if pairs[other]["baseline_p95_ms"] is not None
                ),
                key=lambda other: pairs[other]["baseline_p95_ms"],
                default=None,
            )
            runs[mode].update(
                paired_comparisons=pairs,
                best_latency_baseline=best,
                passes_best_baseline_screen=pairs[best][
                    "passes_synthetic_latency_screen"
                ]
                if best
                else None,
            )
        cases[scenario.name] = {
            "fixture": asdict(scenario),
            "profile": asdict(PROFILES[scenario.workload]),
            "runs": runs,
        }
    return {
        "source": "synthetic-offline-single-slot",
        "fixture_version": FIXTURE_VERSION,
        "calibration_seed": SEED,
        "held_out_arrival_seed": SEED + 1,
        "held_out_phase_seed": SEED + 2,
        "ttl_ms": TTL_MS,
        "maximum_lease_ms": LEASE_MS,
        "covered_limit_microusd": COST_LIMIT_MICROUSD,
        "simultaneous_capacity": simultaneous_capacity(),
        "cases": cases,
    }
