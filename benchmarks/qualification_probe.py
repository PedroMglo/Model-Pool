"""Paired CLI checks on copies of public aggregates. Never add mutations to the ledger."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network

from model_pool_mcp.qualification import read_record, seal

BASE = HERE.parent / "artifacts/benchmarks/experiments"
CHANGES = (
    "unchanged",
    "failed_control",
    "failed_candidate",
    "mixed_evaluators",
    "zero_total",
    "impossible_total",
    "missing_cost",
    "failed_threshold",
    "duplicate",
    "modified",
)


def experiment_files():
    report = json.loads((HERE / "results/promotion-review.json").read_text())
    (target,) = [
        c
        for c in report["comparisons"]
        if c["candidate"] == "cascade"
        and c["control"] == "e5-small"
        and c["ready_for_review"]
    ]
    require(len(target["pairs"]) == 3, "Origin count")
    return [
        read_record(BASE / (key + ".json")) for pair in target["pairs"] for key in pair
    ]


def invoke(rows, change, home):
    data = [r.model_dump(mode="json") for r in rows]
    if change in ("failed_control", "failed_candidate"):
        data[int(change == "failed_candidate")]["decisions"]["failures"] = 1
    elif change == "mixed_evaluators":
        for r in data[2:4]:
            r["evaluator"] = seal("incompatible measurement")
    elif change == "zero_total":
        data[1]["resources"].update(total_ms=0.0, p50_ms=0.0, p95_ms=0.0)
    elif change == "impossible_total":
        data[1]["resources"]["total_ms"] = data[1]["resources"]["p95_ms"] / 2
    elif change == "missing_cost":
        data[1]["resources"]["total_ms"] = None
    elif change == "failed_threshold":
        data[1]["decisions"]["correct"] = 0
    elif change == "duplicate":
        data[2:4] = data[:2]
    paths = []
    for i, r in enumerate(data):
        path = home / (seal(r) + ".json")
        if change == "modified" and i == 1:
            r["score"] = 0.0
        path.write_text(json.dumps(r))
        paths.append(path)
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "qualification", *paths],
        env={**os.environ, "MODEL_POOL_HOME": str(home)},
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    require(str(home) not in p.stdout + p.stderr, "Private path")
    if p.returncode == 1:
        require(
            not p.stdout
            and json.loads(p.stderr)
            == {"error": "invalid_request", "message": "Invalid request"},
            "Unexpected error",
        )
        return {"status": "rejected"}
    require(p.returncode == 0 and not p.stderr, "Unexpected exit")
    output = json.loads(p.stdout)
    result = output["review"]
    require(
        [x["id"] for x in output["experiments"]] == [path.stem for path in paths],
        "Wrong records",
    )
    return {
        "status": "review" if result["ready_for_review"] else "blocked",
        "blockers": result["blockers"],
        "gains": result["gains"],
    }


def main(stage, wheel):
    verify()
    isolation = network()
    installation = HERE / f"results/offline-{stage}.json"
    expected = json.loads(installation.read_text())["installation"]["candidate"][
        "wheel"
    ]
    count = check_install(wheel, expected)
    rows = experiment_files()
    checks = {}
    for change in CHANGES:
        with tempfile.TemporaryDirectory() as home:
            checks[change] = invoke(rows, change, Path(home))
    require(rows == experiment_files(), "Modified input")
    return {
        "protocol": LOCK,
        "isolation": isolation,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("check.py", "disconnected_trial.py", "context_migration.py")
        },
        "installation": digest(installation),
        "wheel": expected,
        "files": count,
        "inputs": [r.key for r in rows],
        "cases": checks,
        "scope": "Two builds in one offline environment, ten CLI calls per build. Three pairs from the cascade against E5 review. Local changes only to temporary copies. Fault injection cannot qualify a model or count as independent evidence.",
    }


if __name__ == "__main__":
    require(sys.argv[1] in ("exactfile", "eligibility"), "Stage")
    print(json.dumps(main(sys.argv[1], Path(sys.argv[2])), indent=2, allow_nan=False))
