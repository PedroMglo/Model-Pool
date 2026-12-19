"""Run or export the research-only absorbing-slab CPU control."""

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from time import perf_counter
from uuid import uuid4

import psutil

from model_pool_mcp.catalog import root
from model_pool_mcp.compute.contracts import (
    LOCAL_CPU,
    SLAB_CHECKPOINTS,
    SLAB_FIXTURE,
    Alternative,
    Implementation,
    RoutingDecision,
    SlabMeasurement,
    Workload,
)
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.lifecycle import DurableAttempt
from model_pool_mcp.compute.scientific import export_slab, slab_result
from model_pool_mcp.service import _release_worker, execution_slot, get_int


def sample_slab(seed):
    import numpy as np

    generator = np.random.Generator(np.random.PCG64(seed))
    checkpoints = []
    previous_samples = transmitted = 0
    started = perf_counter()
    for samples in SLAB_CHECKPOINTS:
        paths = generator.exponential(size=samples - previous_samples)
        transmitted += int(np.count_nonzero(paths >= 1))
        checkpoints.append({"samples": samples, "transmitted": transmitted})
        previous_samples = samples
    return {
        "slab": SlabMeasurement(
            seed=seed,
            numpy_version=np.__version__,
            checkpoints=checkpoints,
            sample_compute_ms=(perf_counter() - started) * 1000,
        ).model_dump(mode="json"),
        "peak_rss_kib": getrusage(RUSAGE_SELF).ru_maxrss,
    }


def run_slab(ledger, seed):
    workload = Workload(
        capability="monte-carlo",
        workload_class=SLAB_FIXTURE,
        size=SLAB_CHECKPOINTS[-1],
        unit="items",
        visibility="synthetic",
        precision="fp64",
        semantics=SLAB_FIXTURE,
    )
    implementation = Implementation(
        implementation_id=SLAB_FIXTURE,
        engine="numpy",
        revision="v1",
        capability=workload.capability,
        precision=workload.precision,
        semantics=workload.semantics,
    )
    with execution_slot():
        attempt = DurableAttempt(ledger, uuid4().hex, 0, workload)
        reasons = []
        if importlib.util.find_spec("numpy") is None:
            reasons.append("numpy-unavailable")
        reserve_mib = get_int("MODEL_POOL_RESERVE_MIB", 2048, 0, 65536)
        if psutil.virtual_memory().available < (reserve_mib + 128) * 2**20:
            reasons.append("host-memory-insufficient")
        decision = RoutingDecision(
            alternatives=(
                Alternative(
                    implementation=implementation,
                    target=LOCAL_CPU,
                    reasons=tuple(reasons),
                ),
            ),
            selected_index=None if reasons else 0,
            rationale="scientific-admission-denied"
            if reasons
            else "operator-local-qualification",
        )
        attempt.update(decision=decision)
        if reasons:
            attempt.update(
                state="final",
                outcome="rejected",
                ended_at=attempt.stamp(),
                error_code=reasons[0],
            )
            return attempt.receipt

        outcome, error_code = "failed", "slab-worker-failed"
        measurement = peak_rss = None
        started = perf_counter()
        attempt.update(state="allocating", allocation_requested_at=attempt.stamp())
        try:
            with subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "scripts.scientific_study",
                    "--worker",
                    "--seed",
                    str(seed),
                ],
                env={
                    **os.environ,
                    "CUDA_VISIBLE_DEVICES": "",
                    "HF_HUB_OFFLINE": "1",
                    "TRANSFORMERS_OFFLINE": "1",
                },
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            ) as worker:
                try:
                    assigned = attempt.stamp()
                    attempt.update(
                        state="running",
                        target=LOCAL_CPU,
                        assignment_id=uuid4().hex,
                        assigned_at=assigned,
                        execution_started_at=assigned,
                        owned=True,
                        release_status="pending",
                    )
                    payload, _ = worker.communicate(timeout=15)
                except BaseException:
                    _release_worker(worker, attempt)
                    raise
                stamp = attempt.stamp()
                attempt.update(
                    state="releasing",
                    release_requested_at=stamp,
                    released_at=stamp,
                    release_status="confirmed",
                )
                if worker.returncode == 0:
                    result = json.loads(payload)
                    candidate = SlabMeasurement.model_validate(result["slab"])
                    measured_rss = result["peak_rss_kib"]
                    if (
                        candidate.seed != seed
                        or type(measured_rss) is not int
                        or measured_rss <= 0
                    ):
                        raise ValueError("Worker provenance was invalid")
                    measurement, peak_rss = candidate, measured_rss
                    outcome = "completed" if measurement.passed else "failed"
                    error_code = None if measurement.passed else "reference-tolerance"
        except subprocess.TimeoutExpired:
            outcome, error_code = "timeout", "slab-worker-timeout"
        except KeyboardInterrupt:
            outcome, error_code = "cancelled", "operator-cancelled"
            raise
        except (ValueError, KeyError, TypeError):
            error_code = "invalid-scientific-output"
        finally:
            attempt.update(
                state="final",
                outcome=outcome,
                error_code=error_code,
                ended_at=attempt.stamp(),
                elapsed_ms=(perf_counter() - started) * 1000,
                slab_measurement=measurement,
                worker_pipeline_ms=measurement.sample_compute_ms
                if measurement
                else None,
                peak_worker_rss_kib=peak_rss,
            )
        return attempt.receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--home", type=Path, help="Existing store for the private compute ledger"
    )
    parser.add_argument("--seed", type=int, default=18)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--export", choices=("json", "csv", "svg"))
    parser.add_argument("--attempt", help="Recorded attempt to export")
    args = parser.parse_args(argv)
    if not 0 <= args.seed < 2**32:
        parser.error("--seed must be an unsigned 32-bit integer")
    if args.worker:
        print(json.dumps(sample_slab(args.seed)))
        return 0
    if args.home is not None:
        if not args.home.is_dir():
            parser.error("--home must be an existing directory")
        os.environ["MODEL_POOL_HOME"] = str(args.home.resolve())
    ledger = Ledger(root())
    if args.export or args.attempt:
        if not (args.export and args.attempt):
            parser.error("--export and --attempt are required together")
        receipt, _ = ledger.attempt(args.attempt)
        if receipt is None or receipt.slab_measurement is None:
            parser.error("No stored slab result for this attempt")
        sys.stdout.write(export_slab(receipt, args.export)[0])
        return 0
    receipt = run_slab(ledger, args.seed)
    stored, _ = ledger.attempt(receipt.attempt_id)
    if stored != receipt:
        raise RuntimeError("The study receipt could not be read back")
    result = (
        slab_result(stored)
        if stored.slab_measurement
        else {
            "attempt_id": stored.attempt_id,
            "outcome": stored.outcome,
            "reason": stored.error_code,
        }
    )
    print(json.dumps(result, indent=2))
    return 0 if stored.outcome == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
