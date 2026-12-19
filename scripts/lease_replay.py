"""Compare lease boundaries on one fixed, entirely synthetic arrival trace."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median

from model_pool_mcp.compute.contracts import (
    Alternative,
    Implementation,
    Target,
    TimingEstimate,
    Workload,
)
from model_pool_mcp.compute.leases import LeaseJob, LeasePolicy, choose_reuse

ARRIVALS_MS = (0, 0, 12_000, 30_000)
SETUP_MS, WORK_MS, CLEANUP_MS = 5_500, 2_500, 500
RATE_MICROUSD_S = 230
ORIGIN = datetime(2026, 12, 19, 12, tzinfo=UTC)
MS = timedelta(milliseconds=1)


def replay(*, batch, max_idle_ms):
    target = Target(
        provider_id="modal",
        plan_id="starter",
        resource_id="nvidia-t4",
        device_kind="gpu",
        account_ref="a" * 32,
    )
    implementation = Implementation(
        implementation_id="fixture.matrix",
        revision="v1",
        capability="matrix-multiply",
        engine="jax",
        device_kind="gpu",
        semantics="fp32-matrix-v1",
        precision="fp32",
    )
    workload = Workload(
        capability=implementation.capability,
        workload_class="matrix-4096",
        size=4096,
        unit="items",
        visibility="synthetic",
    )
    option = Alternative(
        target=target,
        implementation=implementation,
        estimate=TimingEstimate(
            source="synthetic",
            p50_ms=SETUP_MS + WORK_MS,
            p95_ms=SETUP_MS + WORK_MS,
            samples=1,
            observed_from=ORIGIN,
            observed_until=ORIGIN,
        ),
        evidence_observed_at=ORIGIN,
        availability="available",
        fixture_quota_remaining_seconds=90,
    )
    policy = LeasePolicy(
        target=target,
        implementation=implementation,
        observed_at=ORIGIN,
        valid_until=ORIGIN + timedelta(seconds=90),
        max_lease_ms=25_000,
        cleanup_ms=CLEANUP_MS,
        batch=batch,
        max_idle_ms=max_idle_ms,
        remaining_covered_microusd=10_000,
        max_microusd_per_second=RATE_MICROUSD_S,
    )
    pending = {
        f"{i:032x}": LeaseJob(
            job_id=f"{i:032x}",
            workload=workload,
            option=option,
            ready_at=ORIGIN + arrival * MS,
            deadline=ORIGIN + (arrival + 25_000) * MS,
            warm_ms=WORK_MS,
        )
        for i, arrival in enumerate(ARRIVALS_MS, start=1)
    }
    clock = ORIGIN
    latencies, leases = {}, []
    while pending:
        job = pending.pop(next(iter(pending)))
        assigned = max(clock, job.ready_at)
        clock = assigned + (SETUP_MS + WORK_MS) * MS
        latencies[job.job_id] = (clock - job.ready_at) // MS
        idle = 0
        decisions = []
        while True:
            forecast = next(
                (job for job in pending.values() if job.ready_at > clock), None
            )
            decision = choose_reuse(
                policy,
                assigned_at=assigned,
                completed_at=clock,
                now=clock,
                jobs=tuple(pending.values()),
                warm_candidate=forecast,
            )
            decisions.append(decision.mode)
            if decision.mode == "ephemeral":
                break
            if decision.mode == "adaptive-warm":
                # This trace deliberately supplies a perfectly predicted arrival.
                completed_at = clock
                clock = decision.idle_until
                idle += (clock - completed_at) // MS
                decision = choose_reuse(
                    policy,
                    assigned_at=assigned,
                    completed_at=completed_at,
                    now=clock,
                    jobs=tuple(pending.values()),
                    after_idle=True,
                )
                if decision.mode != "batch":
                    break
            job = pending.pop(decision.successor_job_id)
            clock += WORK_MS * MS
            latencies[job.job_id] = (clock - job.ready_at) // MS
        clock += CLEANUP_MS * MS
        leases.append(
            {
                "allocation_to_release_ms": (clock - assigned) // MS,
                "idle_ms": idle,
                "decisions": decisions,
            }
        )
    allocated = sum(lease["allocation_to_release_ms"] for lease in leases)
    return {
        "request_to_result_ms": list(latencies.values()),
        "request_to_result_median_ms": median(latencies.values()),
        "allocated_ms": allocated,
        "useful_work_ms": len(latencies) * WORK_MS,
        "idle_ms": sum(lease["idle_ms"] for lease in leases),
        "estimated_microusd": (allocated * RATE_MICROUSD_S + 999) // 1000,
        "leases": leases,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline", action="store_true", help="Run the causal held-out study"
    )
    parser.add_argument("--case", help="Select one offline scenario")
    parser.add_argument("--mode", help="Select one offline policy")
    parser.add_argument(
        "--ledger-home", type=Path, help="Record one replay in an existing store"
    )
    args = parser.parse_args()
    if (args.case or args.mode or args.ledger_home) and not args.offline:
        parser.error("--case, --mode and --ledger-home require --offline")
    if args.offline:
        from scripts.lease_offline_study import MODES, SCENARIOS, evaluate, study

        if args.case or args.mode or args.ledger_home:
            scenario = next(
                (case for case in SCENARIOS if case.name == args.case), None
            )
            if scenario is None or args.mode not in MODES:
                parser.error(
                    "Choose an existing scenario and mode with --case and --mode"
                )
            ledger = None
            if args.ledger_home is not None:
                from model_pool_mcp.compute.ledger import Ledger

                if not args.ledger_home.is_dir():
                    parser.error("--ledger-home must be an existing directory")
                ledger = Ledger(args.ledger_home)
            result = evaluate(scenario, args.mode, ledger=ledger)
        else:
            result = study()
    else:
        result = {
            "source": "synthetic-fixed-arrivals-perfect-forecast",
            "arrival_ms": ARRIVALS_MS,
            "ephemeral": replay(batch=False, max_idle_ms=0),
            "batch": replay(batch=True, max_idle_ms=0),
            "adaptive_warm": replay(batch=True, max_idle_ms=5000),
        }
    print(json.dumps(result, indent=2))
