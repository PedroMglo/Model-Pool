"""Collect and compare the fixed matrix probe through the existing compute ledger."""

import argparse
import json
import os
import subprocess
import sys
from collections import Counter, defaultdict
from statistics import median
from time import monotonic
from uuid import uuid4

from model_pool_mcp.catalog import root
from model_pool_mcp.compute.capacity import percentile
from model_pool_mcp.compute.contracts import (
    Alternative,
    Implementation,
    RoutingDecision,
    Target,
)
from model_pool_mcp.compute.ledger import Attempt, Ledger
from model_pool_mcp.compute.local import target as cpu_target
from model_pool_mcp.compute.local_cuda import cuda_worker_released, probe_cuda
from model_pool_mcp.compute.phases import phases
from model_pool_mcp.service import _release_worker, execution_slot
from scripts.colab_tensor_fixture import (
    FIXTURE_ID,
    INPUT_SHA256,
    ITERATIONS,
    JAX_VERSIONS,
    SIZE,
    WORKLOAD,
    fixture_source,
    measure_fixture,
)


def local_sample(ledger, backend):
    """Measure one independent process, including preflight and verified exit."""
    code = fixture_source(backend)
    target = (
        cpu_target()
        if backend == "cpu"
        else Target(
            provider_id="local",
            plan_id="host",
            resource_id="cuda",
            device_kind="gpu",
        )
    )
    attempt = Attempt(ledger, uuid4().hex, 0, WORKLOAD)
    implementation = Implementation(
        implementation_id=FIXTURE_ID,
        capability=WORKLOAD.capability,
        engine="jax-xla",
        device_kind=target.device_kind,
        precision=WORKLOAD.precision,
    )

    def select(resource):
        attempt.update(
            decision=RoutingDecision(
                alternatives=(
                    Alternative(implementation=implementation, target=resource),
                ),
                selected_index=0,
                rationale="operator-local-qualification",
            )
        )

    select(target)
    outcome, error_code = "failed", None
    measurement = pipeline_ms = execution_ms = None
    try:
        if backend == "gpu":
            device = probe_cuda()
            select(device.target)
            if device.busy:
                raise ValueError("An existing CUDA process occupies the device")
            target = device.target
        environment = {
            **os.environ,
            "CUDA_VISIBLE_DEVICES": "0" if backend == "gpu" else "",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
        }
        attempt.update(state="allocating", allocation_requested_at=attempt.stamp())
        started = monotonic()
        with subprocess.Popen(
            [sys.executable, "-c", code],
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        ) as process:
            stamp = attempt.stamp()
            attempt.update(
                state="running",
                target=target,
                assignment_id=uuid4().hex,
                assigned_at=stamp,
                execution_started_at=stamp,
                owned=True,
                release_status="pending",
            )
            try:
                stdout, _ = process.communicate(timeout=90)
            except BaseException:
                _release_worker(process, attempt)
                raise
            finally:
                execution_ms = (monotonic() - started) * 1000
        release_requested = attempt.stamp()
        release_started = monotonic()
        released = backend == "cpu" or cuda_worker_released(process.pid)
        attempt.update(
            release_requested_at=release_requested,
            released_at=attempt.stamp() if released else None,
            release_status="confirmed" if released else "unknown",
            teardown_ms=(monotonic() - release_started) * 1000,
        )
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, "matrix fixture")
        measurement, pipeline_ms = measure_fixture(
            stdout,
            backend=backend,
            hardware=target.hardware if backend == "gpu" else None,
        )
        outcome = "completed"
    except subprocess.TimeoutExpired:
        outcome, error_code = "timeout", "fixture-timeout"
    except KeyboardInterrupt:
        outcome, error_code = "cancelled", "operator-cancelled"
        raise
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        error_code = "fixture-failed"
        print(f"Matrix pilot failed ({type(error).__name__})", file=sys.stderr)
    finally:
        attempt.update(
            state="final",
            outcome=outcome,
            error_code=error_code,
            ended_at=attempt.stamp(),
            elapsed_ms=execution_ms,
            worker_pipeline_ms=pipeline_ms,
            tensor_measurement=measurement,
        )
    return attempt.receipt


def _signature(measurement):
    if measurement is None or measurement.jaxlib_version is None:
        return None
    if not (
        measurement.fixture_id == FIXTURE_ID
        and measurement.input_sha256 == INPUT_SHA256
        and measurement.size == SIZE
        and len(measurement.computation_ms) == ITERATIONS
        and measurement.jax_version in JAX_VERSIONS
        and measurement.jax_version == measurement.jaxlib_version
        and measurement.validated_cells == 17
        and measurement.max_absolute_error <= 1e-4
    ):
        return None
    return (
        measurement.input_sha256,
        measurement.size,
        len(measurement.computation_ms),
        measurement.precision,
        measurement.jax_version,
        measurement.jaxlib_version,
        measurement.numpy_version,
    )


def compare(receipts):
    """Summarize homogeneous series and compare paired fixture definitions."""
    if len({row.attempt_id for row in receipts}) != len(receipts):
        raise ValueError("Each benchmark receipt must be supplied only once")
    cohorts = defaultdict(list)
    for row in receipts:
        if row.workload != WORKLOAD or row.source not in (
            "local-worker",
            "provider-pilot",
        ):
            raise ValueError("The receipt is outside the fixed matrix qualification")
        selection = row.decision.selection if row.decision else None
        target = row.target or (selection.target if selection else None)
        if not target:
            raise ValueError("A benchmark receipt requires a resource scope")
        cohorts[target].append(row)

    summaries = []
    for target, rows in cohorts.items():
        timings = [
            phases(row)
            for row in rows
            if _signature(row.tensor_measurement) is not None
            and row.outcome == "completed"
            and row.release_status == "confirmed"
            and row.released_at > row.created_at
        ]
        signatures = {_signature(row.tensor_measurement) for row in rows} - {None}
        signature = signatures.pop() if len(signatures) == 1 else None
        homogeneous = signature is not None and bool(timings)
        durations = [item["request_to_release_ms"] for item in timings]
        summaries.append(
            {
                "target": target,
                "signature": signature,
                "observed_samples": len(rows),
                "comparable_samples": len(timings) if homogeneous else 0,
                "outcomes": dict(
                    Counter(
                        f"{row.outcome or row.state}/{row.release_status}"
                        for row in rows
                    )
                ),
                "median_end_to_end_ms": median(durations) if homogeneous else None,
                "median_computation_ms": median(
                    item["computation_ms"] for item in timings
                )
                if homogeneous
                else None,
                "p95_end_to_end_ms": percentile(durations, 0.95)
                if homogeneous and len(durations) == len(rows) and len(durations) >= 20
                else None,
                "receipt_ids": [row.attempt_id for row in rows],
            }
        )

    observed_local = [arm for arm in summaries if not arm["target"].external]
    for row in summaries:
        if not row["target"].external:
            continue
        local = [
            arm
            for arm in observed_local
            if arm["signature"] == row["signature"] and arm["signature"]
        ]
        medians = [arm for arm in local if arm["median_end_to_end_ms"] is not None]
        baseline = min(
            medians, key=lambda arm: arm["median_end_to_end_ms"], default=None
        )
        row["screen_baseline"] = baseline["target"] if baseline else None
        row["median_end_to_end_gain_fraction"] = (
            1 - row["median_end_to_end_ms"] / baseline["median_end_to_end_ms"]
            if baseline and row["median_end_to_end_ms"] is not None
            else None
        )
        # A local arm under screening can still overturn the apparent remote advantage.
        eligible = (
            local
            and len(local) == len(observed_local)
            and all(arm["p95_end_to_end_ms"] is not None for arm in local)
        )
        qualified = (
            min(local, key=lambda arm: arm["p95_end_to_end_ms"]) if eligible else None
        )
        row["p95_baseline"] = qualified["target"] if qualified else None
        gain = (
            (qualified["p95_end_to_end_ms"] - row["p95_end_to_end_ms"])
            / qualified["p95_end_to_end_ms"]
            if qualified and row["p95_end_to_end_ms"] is not None
            else None
        )
        row["p95_gain_fraction"] = gain
        row["clears_p95_gain_threshold"] = gain >= 0.20 if gain is not None else None
    return summaries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", action="append", choices=("cpu", "gpu"), default=[])
    parser.add_argument("--repeat", type=int, choices=(1, 3, 5, 20), default=3)
    parser.add_argument("--receipt", action="append", default=[], metavar="ATTEMPT_ID")
    args = parser.parse_args()
    if not (args.local or args.receipt):
        parser.error(
            "provide a local backend or one or more existing receipt identifiers"
        )
    ledger = Ledger(root())
    receipts = []
    for attempt_id in args.receipt:
        row, _ = ledger.attempt(attempt_id)
        if row is None:
            parser.error("benchmark receipt does not exist")
        receipts.append(row)
    backends = tuple(dict.fromkeys(args.local))
    for index in range(args.repeat):
        for backend in backends if index % 2 == 0 else reversed(backends):
            with execution_slot():
                receipts.append(local_sample(ledger, backend))
    print(
        json.dumps(
            compare(receipts),
            default=lambda target: target.model_dump(mode="json"),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
