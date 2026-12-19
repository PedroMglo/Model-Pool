"""Replay one seeded 100-task scientific manifest on isolated synthetic resources."""

import argparse
import base64
import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from random import Random
from uuid import uuid4

from model_pool_mcp.compute.capacity import percentile
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.portfolio import export_portfolio_csv
from scripts.lease_offline_study import predict, simultaneous_capacity

VERSION = "scientific-portfolio-v1"
SEED = 1818
FAMILIES = ("monte-carlo", "tensor", "bayesian", "rendering")
TRACES = ("regular", "sparse", "bursty", "sustained")
GIB = 1024
LEASE_LIMIT_MS = 60_000
HORIZON_MS = 360_000
MODAL_LIMIT_MICROUSD = 27_000_000
RATE_MICROUSD_S = 230
LOCAL = ("cpu", "rtx")
REMOTE = ("colab-t4", "colab-tpu", "kaggle-t4", "kaggle-tpu", "modal-t4")
STRATEGIES = {
    "cpu-only": ("cpu",),
    "cpu-and-rtx": LOCAL,
    **{resource: (resource,) for resource in REMOTE},
    "fixed": (*LOCAL, *REMOTE),
    "automatic": (*LOCAL, *REMOTE),
}


@dataclass(frozen=True)
class Task:
    id: str
    family: str
    fixture: str
    revision: str
    parameters: dict
    seed: int
    priority: int
    deadline_ms: int
    memory_mib: int
    eligible_engines: tuple[str, ...]
    output: str
    validation: str


@dataclass(frozen=True)
class Arrival:
    task: Task
    at_ms: int
    cancel_at_ms: int | None

    @property
    def deadline(self):
        return self.at_ms + self.task.deadline_ms


@dataclass
class Slot:
    resource: str
    free_mib: int
    free_at: int = 0
    completed_at: int | None = None
    lease_started: int | None = None
    fixture: tuple[str, str] | None = None
    idle_until: int | None = None

    @property
    def external(self):
        return self.resource in REMOTE


def manifest():
    rng = Random(SEED)
    tasks = []
    for index in range(25):
        level = index % 5
        deadline = (12_000, 30_000, 60_000, 90_000, 120_000)[level]
        for family in FAMILIES:
            fixture, parameters, memory, engines, output, validation = {
                "monte-carlo": (
                    "mcx-cube60",
                    {"photons": (10**6, 10**7, 10**8, 10**9, 10**10)[level]},
                    512,
                    ("pmcx",),
                    "normalized fluence depth profile",
                    "finite non-negative fluence; same geometry and independent reference",
                ),
                "tensor": (
                    "synthetic-rectangular-chain-v1",
                    {
                        "repeat": (1, 8, 64, 128, 256)[level],
                        "size_scale": 1 if level < 3 else 2,
                    },
                    (128, 256, 512, 10 * GIB, 14 * GIB)[level],
                    ("numpy", "jax-cuda"),
                    "FP32 Frobenius norm",
                    "relative residual at most 5e-6 against FP64",
                ),
                "bayesian": (
                    "radon_mn-radon_pooled",
                    {
                        "chains": 4,
                        "draws_per_chain": (1000, 5000, 20_000, 60_000, 120_000)[level],
                    },
                    (128, 128, 256, 384, 640)[level],
                    ("numpy-direct",),
                    "posterior mean, interval and trace",
                    "PosteriorDB comparison and split R-hat",
                ),
                "rendering": (
                    "classroom-cc0-frame1-v1",
                    {
                        "width": (320, 640, 1280, 1920, 3840)[level],
                        "height": (180, 360, 720, 1080, 2160)[level],
                        "samples": (4, 16, 32, 64, 128)[level],
                        "frame": 1 + index // 5,
                    },
                    (1536, 2048, 3072, 4096, 6144)[level],
                    ("cycles-cpu", "cycles-cuda", "cycles-optix"),
                    "RGB preview",
                    "finite nonblank image and matching camera reference",
                ),
            }[family]
            tasks.append(
                Task(
                    f"{family}-{index + 1:02d}",
                    family,
                    fixture,
                    "v2" if index % 9 == 8 else "v1",
                    parameters,
                    rng.getrandbits(32),
                    1 + index % 3,
                    deadline,
                    memory,
                    engines,
                    output,
                    validation,
                )
            )
    return tuple(tasks)


def arrivals(tasks, trace):
    rng = Random(SEED + 1)
    rows = []
    clock = 0
    for index, task in enumerate(tasks):
        cancel = clock + 1_800 if index % 23 == 22 else None
        rows.append(Arrival(task, clock, cancel))
        interval = {
            "regular": 1700,
            "sparse": 4200,
            "bursty": 7000 if index % 8 == 7 else 0,
            "sustained": 450,
        }[trace]
        clock += max(0, interval + rng.randint(-120, 120))
    return tuple(rows)


def calibration(store):
    def read(name):
        path = store / name
        if not path.is_file():
            return None
        with path.open("rb") as stream:
            raw = stream.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError(f"{name} exceeds the calibration bound")
        return {
            "artifact": name,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "record": json.loads(raw),
        }

    return {
        "tensor": read("tensor-compute.json"),
        "bayesian": read("posterior-radon.json"),
        "rendering": read("classroom-cpu-4.json"),
        "rendering-rtx": read("classroom-cuda-comparison.json"),
        "monte-carlo": read("mcx-cube60.json"),
    }


def phases(task, resource, known, trace, *, warm=False):
    source = known.get(task.family)
    if source is None:
        return None, "no-local-calibration"
    record = source["record"]
    if task.revision != "v1":
        return None, "unqualified-revision"
    if task.family != "rendering" and record.get("validation_passed") is not True:
        return None, "calibration-invalid"
    if task.family == "bayesian" and resource != "cpu":
        return None, "direct-sampler-is-cpu-only"
    if task.family == "rendering" and resource != "cpu":
        calibrated = known.get("rendering-rtx") if resource == "rtx" else None
        if not calibrated or not (
            calibrated["record"].get("validation_passed")
            and calibrated["record"].get("release_verified")
        ):
            return None, "render-backend-unqualified"
        record = calibrated["record"]
    if task.family == "monte-carlo" and resource != "rtx":
        return None, "cube60-backend-unqualified"
    if resource.endswith("tpu"):
        return None, "no-qualified-xla-implementation-for-this-fixture"
    external = resource in REMOTE

    def ms(value):
        return max(1, round(value))

    if task.family == "tensor":
        compute = (
            record["median_compute_ms"]
            * task.parameters["repeat"]
            * task.parameters["size_scale"] ** 3
        )
        if resource != "cpu":
            # A hypothetical ratio, not a result on this exact contraction.
            compute = compute * (0.25 if resource == "rtx" else 0.45)
    elif task.family == "bayesian":
        compute = (
            record["sampling_ms"]
            * task.parameters["draws_per_chain"]
            / record["draws_per_chain"]
        )
    elif task.family == "rendering":
        compute = (
            record["frame_seconds_through_png"]
            * 1000
            * task.parameters["width"]
            * task.parameters["height"]
            / (320 * 180)
            * task.parameters["samples"]
            / 4
        )
    else:
        compute = 1000 * task.parameters["photons"] / record["photons_per_second"]
    queue = {"colab-t4": 4037, "kaggle-t4": 6000, "modal-t4": 2990}.get(resource, 0)
    if external and trace == "sustained":
        queue *= 3
    setup = 0 if warm else {"cpu": 150, "rtx": 1800}.get(resource, 4200)
    if task.family == "bayesian":
        setup = ms(record["grid_setup_ms"])
    return {
        "queue": 0 if warm else queue,
        "setup": setup,
        "transfer": 300 if external else 0,
        "compute": ms(compute),
        "validation": 25,
        "cleanup": 1300 if external else 40,
    }, None


def evaluate(workload, strategy, trace, known, rtx_free_mib, host_mib):
    events = list(arrivals(workload, trace))
    slots = {
        key: Slot(
            key,
            host_mib if key == "cpu" else rtx_free_mib if key == "rtx" else 14 * GIB,
        )
        for key in STRATEGIES[strategy]
    }
    if trace == "sustained" and "rtx" in slots:
        slots["rtx"].free_mib = min(slots["rtx"].free_mib, GIB)
    automatic = strategy == "automatic"
    now = cost = allocations = cold_starts = allocated = idle = 0
    waiting, history, results, intervals = [], [], {}, []
    no_option = {}
    fixed = {
        "tensor": "rtx",
        "bayesian": "cpu",
        "monte-carlo": "rtx",
        "rendering": "cpu",
    }

    def finish(item, status, **fields):
        results[item.task.id] = {"status": status, "arrival_ms": item.at_ms, **fields}

    def release(slot):
        nonlocal allocated, cost
        end = slot.completed_at + (1300 if slot.external else 40)
        intervals.append((slot.resource, slot.lease_started, end))
        if slot.external:
            allocated += end - slot.lease_started
        if slot.resource == "modal-t4":
            cost += ((end - slot.lease_started) * RATE_MICROUSD_S + 999) // 1000
        slot.free_at = end
        slot.lease_started = slot.completed_at = slot.idle_until = slot.fixture = None

    while now <= HORIZON_MS:
        while events and events[0].at_ms <= now:
            item = events.pop(0)
            waiting.append(item)
            history.append(item)
        for item in waiting.copy():
            if item.cancel_at_ms is not None and item.cancel_at_ms <= now:
                waiting.remove(item)
                finish(item, "cancelled", reason="cancelled-before-start")
            elif item.deadline <= now:
                waiting.remove(item)
                reasons = no_option.get(item.task.id, {})
                blockers = set(reasons.values())
                unavailable = {
                    "no-local-calibration",
                    "unqualified-revision",
                    "calibration-invalid",
                    "direct-sampler-is-cpu-only",
                    "render-backend-unqualified",
                    "cube60-backend-unqualified",
                    "no-qualified-xla-implementation-for-this-fixture",
                }
                status = (
                    "unsupported"
                    if blockers and blockers <= unavailable
                    else "refused"
                    if blockers
                    and blockers
                    <= unavailable
                    | {
                        "credit-ceiling",
                        "insufficient-per-device-headroom",
                        "fixed-policy",
                    }
                    else "deferred"
                )
                finish(item, status, reason="no-dispatch-by-deadline", reasons=reasons)
        used = set()
        for item in sorted(
            waiting, key=lambda a: (-a.task.priority, a.deadline, a.task.id)
        ):
            candidates, reasons = [], {}
            task = item.task
            for name, lane in slots.items():
                compatible = lane.fixture == (task.fixture, task.revision)
                warm = (
                    automatic
                    and compatible
                    and lane.completed_at is not None
                    and lane.completed_at <= now
                    and (
                        now == lane.completed_at
                        or lane.idle_until is not None
                        and now < lane.idle_until
                    )
                )
                timing, reason = phases(task, name, known, trace, warm=warm)
                if (
                    reason is None
                    and strategy == "fixed"
                    and name != fixed[task.family]
                ):
                    reason = "fixed-policy"
                if reason is None and task.memory_mib > lane.free_mib:
                    reason = "insufficient-per-device-headroom"
                if reason is None:
                    result_time = now + sum(timing.values()) - timing["cleanup"]
                    if result_time > item.deadline or result_time > HORIZON_MS:
                        reason = "deadline"
                    elif (
                        lane.external
                        and sum(timing.values()) > LEASE_LIMIT_MS
                        or (
                            warm
                            and result_time + timing["cleanup"]
                            > lane.lease_started + LEASE_LIMIT_MS
                        )
                    ):
                        reason = "lease-cap"
                    elif (
                        name in used
                        or lane.free_at > now
                        or (lane.lease_started is not None and not warm)
                    ):
                        reason = "slot-occupied"
                    elif (
                        name == "modal-t4"
                        and not warm
                        and cost + LEASE_LIMIT_MS * RATE_MICROUSD_S // 1000
                        > MODAL_LIMIT_MICROUSD
                    ):
                        reason = "credit-ceiling"
                    else:
                        candidates.append(
                            (result_time, lane.external, name, timing, warm)
                        )
                if reason:
                    reasons[name] = reason
            if not candidates:
                no_option[task.id] = reasons
                continue
            result_time, external, name, timing, warm = min(
                candidates, key=lambda row: row[:3]
            )
            best_local = min(
                (row for row in candidates if not row[1]),
                key=lambda row: row[:3],
                default=None,
            )
            if (
                automatic
                and external
                and best_local
                and (result_time - now > 0.8 * (best_local[0] - now))
            ):
                reasons[name] = "local-preference-below-gain-threshold"
                result_time, external, name, timing, warm = best_local
            lane = slots[name]
            if (
                item.cancel_at_ms is not None
                and item.cancel_at_ms < now + timing["queue"]
            ):
                lane.free_at = item.cancel_at_ms
                used.add(name)
                waiting.remove(item)
                finish(
                    item,
                    "cancelled",
                    reason="cancelled-in-assignment-queue",
                    resource=name,
                )
                continue
            if warm:
                idle += now - lane.completed_at
            else:
                lane.lease_started = now + timing["queue"]
                if external:
                    allocations += 1
                cold_starts += 1
            completed = not (
                item.cancel_at_ms is not None and item.cancel_at_ms <= result_time
            )
            lane.completed_at = result_time if completed else item.cancel_at_ms
            lane.free_at = lane.completed_at
            lane.fixture = (task.fixture, task.revision) if completed else None
            lane.idle_until = None
            used.add(name)
            waiting.remove(item)
            finish(
                item,
                "scheduled-completion" if completed else "cancelled",
                resource=name,
                started_ms=now,
                result_ms=lane.completed_at,
                phases_ms=timing,
                reused=warm,
                reasons=reasons,
                scientific_validation="unobserved",
                evidence_source="simulated-schedule",
            )
        for lane in slots.values():
            if lane.completed_at is None or lane.completed_at > now:
                continue
            if (
                automatic
                and lane.resource == "modal-t4"
                and lane.fixture
                and lane.idle_until is None
            ):
                observed = tuple(
                    item
                    for item in history
                    if (item.task.fixture, item.task.revision) == lane.fixture
                )
                forecast, _ = predict((), observed, now, True)
                if (
                    forecast is not None
                    and forecast < lane.lease_started + LEASE_LIMIT_MS - 1300
                ):
                    lane.idle_until = forecast
            if lane.idle_until is not None and now < lane.idle_until:
                continue
            if lane.idle_until is not None:
                idle += now - lane.completed_at
                lane.completed_at = now
            release(lane)
        if (
            not events
            and not waiting
            and all(lane.lease_started is None for lane in slots.values())
        ):
            break
        upcoming = [HORIZON_MS + 1]
        if events:
            upcoming.append(events[0].at_ms)
        for lane in slots.values():
            upcoming.extend(
                value
                for value in (lane.free_at, lane.idle_until)
                if value is not None and value > now
            )
        for item in waiting:
            upcoming.extend(
                value
                for value in (item.deadline, item.cancel_at_ms)
                if value is not None and value > now
            )
        now = min(upcoming)
    for item in [*waiting, *events]:
        rejected = no_option.get(item.task.id, {})
        finish(item, "unfinished", reason="study-horizon", reasons=rejected)
    if results.keys() != {task.id for task in workload}:
        raise RuntimeError(
            "The scheduled portfolio did not reconcile every logical task"
        )
    completion = [
        row for row in results.values() if row["status"] == "scheduled-completion"
    ]
    observed_release = max((end for _, _, end in intervals), default=None)
    durations = [row["result_ms"] - row["arrival_ms"] for row in completion]
    by_family = {
        family: dict(
            Counter(
                results[task.id]["status"] for task in workload if task.family == family
            )
        )
        for family in FAMILIES
    }
    return {
        "outcomes": dict(Counter(row["status"] for row in results.values())),
        "tasks": results,
        "outcomes_by_family": by_family,
        "full_makespan_ms": None,
        "scientifically_validated": 0,
        "valid_tasks_per_hour": None,
        "scheduled_completions": len(completion),
        "allocations": allocations,
        "scheduled_completions_per_hour": len(completion) * 3_600_000 / HORIZON_MS,
        "cold_starts": cold_starts,
        "allocated_remote_ms": allocated,
        "idle_remote_ms": idle,
        "estimated_modal_microusd": cost,
        "simulated_last_release_ms": observed_release,
        "observed_verified_release_ms": None,
        "p50_scheduled_latency_ms": percentile(durations, 0.50) if durations else None,
        "p95_scheduled_latency_ms": percentile(durations, 0.95)
        if len(durations) >= 20
        else None,
        "policy_violations": {
            "lease_expirations_exceeded": sum(
                end - start > LEASE_LIMIT_MS
                for resource, start, end in intervals
                if resource in REMOTE
            ),
            "modal_uncovered_microusd": max(0, cost - MODAL_LIMIT_MICROUSD),
        },
    }


def run(store, rtx_free_mib, host_mib):
    tasks = manifest()
    known = calibration(store)
    traces = {}
    for trace in TRACES:
        strategies = {
            strategy: evaluate(tasks, strategy, trace, known, rtx_free_mib, host_mib)
            for strategy in STRATEGIES
        }
        common = set.intersection(
            *(
                {
                    key
                    for key, row in result["tasks"].items()
                    if row["status"] == "scheduled-completion"
                }
                for result in strategies.values()
            )
        )
        for result in strategies.values():
            subset = [result["tasks"][key] for key in common]
            result["common_subset_elapsed_ms"] = (
                max(row["result_ms"] for row in subset)
                - min(row["arrival_ms"] for row in subset)
                if subset
                else None
            )
        baseline_name = max(
            (name for name in strategies if name != "automatic"),
            key=lambda name: strategies[name]["scheduled_completions"],
        )
        baseline = strategies[baseline_name]["tasks"]
        automatic = strategies["automatic"]["tasks"]
        pairs = [
            (baseline[task.id], automatic[task.id])
            for task in tasks
            if baseline[task.id]["status"]
            == automatic[task.id]["status"]
            == "scheduled-completion"
        ]
        paired = {
            "baseline": baseline_name,
            "matched_jobs": len(pairs),
            "baseline_elapsed_ms": max(
                (left["result_ms"] for left, _ in pairs), default=None
            ),
            "automatic_elapsed_ms": max(
                (right["result_ms"] for _, right in pairs), default=None
            ),
        }
        if pairs:
            origin = min(left["arrival_ms"] for left, _ in pairs)
            paired["baseline_elapsed_ms"] -= origin
            paired["automatic_elapsed_ms"] -= origin
        traces[trace] = {
            "common_completed_task_ids": sorted(common),
            "strategies": strategies,
            "automatic_against_best_scheduled_baseline": paired,
        }
    encoded_tasks = [asdict(task) for task in tasks]
    evidence_keys = {
        "tensor": (
            "precision",
            "relative_residual",
            "reference_frobenius_norm",
            "input_sha256",
            "validation_passed",
        ),
        "bayesian": (
            "parameters",
            "chains",
            "draws_per_chain",
            "reference_sha256",
            "validation_passed",
        ),
        "rendering": (
            "frame_seconds_through_png",
            "samples",
            "width",
            "height",
            "image_sha256",
            "scene_sha256",
        ),
        "monte-carlo": (
            "quantity",
            "units",
            "depth_profile_standard_deviation",
            "relative_profile_residual",
            "validation_passed",
        ),
    }
    calibrations = {}
    for family in FAMILIES:
        evidence = known[family]
        if not evidence:
            calibrations[family] = None
            continue
        record = evidence["record"]
        calibrations[family] = {
            "artifact": evidence["artifact"],
            "sha256": evidence["sha256"],
            "source": "measured-local",
            "scientific_summary": {
                key: record[key] for key in evidence_keys[family] if key in record
            },
        }
    render = calibrations["rendering"]
    preview = store / "classroom-cpu-4.png"
    if render and preview.is_file() and preview.stat().st_size <= 256 * 1024:
        image = preview.read_bytes()
        if hashlib.sha256(image).hexdigest() == render["scientific_summary"].get(
            "image_sha256"
        ):
            render["preview_png"] = base64.b64encode(image).decode("ascii")
    return {
        "version": VERSION,
        "seed": SEED,
        "source": "simulated-schedule",
        "horizon_ms": HORIZON_MS,
        "manifest_sha256": hashlib.sha256(
            json.dumps(encoded_tasks, sort_keys=True).encode()
        ).hexdigest(),
        "rtx_free_mib": rtx_free_mib,
        "host_available_mib": host_mib,
        "calibrations": calibrations,
        "manifest": encoded_tasks,
        "traces": traces,
        "concurrent_capacity_mock": simultaneous_capacity(),
        "rendering_rtx_calibration": {
            key: known["rendering-rtx"][key] for key in ("artifact", "sha256")
        }
        if known["rendering-rtx"]
        else None,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True, type=Path)
    parser.add_argument("--rtx-free-mib", required=True, type=int)
    parser.add_argument("--host-available-mib", required=True, type=int)
    parser.add_argument("--csv", type=Path)
    parser.add_argument(
        "--record",
        action="store_true",
        help="Persist this study in the existing store ledger",
    )
    args = parser.parse_args(argv)
    if not 0 <= args.rtx_free_mib <= 8192 or not 0 <= args.host_available_mib <= 65536:
        parser.error("Use bounded measured headroom in MiB")
    data = run(args.store, args.rtx_free_mib, args.host_available_mib)
    if args.record:
        study_id = uuid4().hex
        data["study_id"] = study_id
        Ledger(args.store).save_portfolio(study_id, data)
    if args.csv:
        with args.csv.open("x", newline="") as output:
            output.write(export_portfolio_csv(data))
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
