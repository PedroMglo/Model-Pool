"""CLI-only resource diagnostics with a native, a worker and a model request."""

import json
import subprocess
import sys
from pathlib import Path

import fusion_contention as trial
import mixed_queue
from check import HERE, digest, require
from disconnected_trial import network
from squad_context import read


def measure(request, n, private, *, models, worker):
    reply = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "benchmark", "--repeat", str(n)],
        input=json.dumps(request),
        text=True,
        capture_output=True,
        check=True,
        timeout=120,
    )
    require(
        not any(key in reply.stdout + reply.stderr for key in private), "Private marker"
    )
    data = json.loads(reply.stdout)
    samples = data["samples"]
    ns = sorted(s["wall_ns"] for s in samples)
    require(
        data["status"] == "ok"
        and data["sample_count"] == data["success_count"] == len(samples) == n
        and ns[0] > 0
        and data["p50_wall_ns"] == ns[(n - 1) // 2]
        and data["p95_wall_ns"] == ns[(n * 95 - 1) // 100]
        and data["caller_lifetime_peak_kib"] > 0,
        "CLI benchmark",
    )
    for s in samples:
        require(
            s["status"] == "ok"
            and s["steps_used"] == 1
            and s["models_loaded"] == models
            and not s["generative_calls"]
            and len(s["operations"]) == 1,
            "Costs",
        )
        op = s["operations"][0]
        if worker:
            require(
                s["worker_tree_peak_kib"] >= op["peak_worker_rss_kib"] > 0,
                "Worker tree",
            )
        else:
            require(
                s["worker_tree_peak_kib"] is None
                and op["peak_worker_rss_kib"] is None
                and op["peak_tree_rss_kib"] == 0
                and "scope" not in op["provenance"],
                "Native",
            )
    require(
        data["max_observed_worker_tree_kib"]
        == (max(s["worker_tree_peak_kib"] for s in samples) if worker else None),
        "Maximum",
    )
    return {k: v for k, v in data.items() if k not in ("samples", "host")}


def profile():
    inputs = trial.cases()
    require(trial.plan(inputs) == read(trial.PLAN), "Drift")
    request = inputs[0][0]
    scope = request["inputs"]["rank_fusion"]["lists"][0]["scope"]
    code = "def local_private_example(): return 42"
    inspect = {"capabilities": ["inspect_python"], "inputs": {"code": code}}
    job = mixed_queue.request(0, False)
    private = [
        scope,
        "local_private_example",
        str(HERE.parent),
        *job["inputs"]["texts"],
    ]
    return {
        "plan": digest(trial.PLAN),
        "adapter": digest(Path(__file__)),
        "network": network(),
        "fusion": measure(request, 30, private, models=0, worker=False),
        "inspect": measure(inspect, 5, private, models=0, worker=True),
        "embed": measure(job, 5, private, models=1, worker=True),
        "scope": "Separate local CLI runs. Process high-water marks include CLI startup and all repetitions. No inference-quality or request-level RAM guarantee.",
    }


if __name__ == "__main__":
    print(json.dumps(profile(), sort_keys=True, allow_nan=False, indent=2))
