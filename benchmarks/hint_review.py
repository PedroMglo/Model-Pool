"""Recheck the installed offline planner against consumer-side loss arithmetic."""

import json
import subprocess
import sys
from pathlib import Path

from additional_records import RESULTS, service_requests
from check import HERE, digest, require
from clinc_transfer import group
from delivery import confirm_wheel, tree
from disconnected_trial import network
from open_transfer import cohorts
from squad_context import read

from examples import review_choice
from model_pool_mcp import review_selection as planner
from model_pool_mcp.open_set import open_set
from model_pool_mcp.qualification import seal


def populations():
    yield from cohorts()
    pairs = group(service_requests())
    for name in sorted(read(RESULTS / "hint.json")["services"]):
        yield (
            "hint3." + name,
            {k: p for k, p in pairs.items() if k.startswith(name + ".")},
        )


def compare(pairs, limits):
    records = HERE.parent / "artifacts/benchmarks/experiments"
    paths = [records / (row.key + ".json") for pair in pairs.values() for row in pair]
    cmd = [
        sys.executable,
        "-m",
        "model_pool_mcp.cli",
        "qualification",
        "--review",
        json.dumps(limits),
        *paths,
    ]
    raw = subprocess.run(cmd, capture_output=True, timeout=60, check=True)
    data = json.loads(raw.stdout)
    require(
        not raw.stderr
        and not data["promotion"]
        and data == planner.review_report(paths, limits),
        "CLI mismatch",
    )
    price = limits["error_cost"]
    feasible = []
    for a, b in pairs.values():
        reference = open_set(a, b, price)
        item = data["options"][a.configuration]
        require(
            item["records"] == reference["records"]
            and item["loss"] == reference["loss"]["total"]
            and item["pooled"] == reference["pooled"]
            and item["qualification_blockers"],
            "Evidence",
        )
        if "max_p95_ms" in limits:
            require("latency_limit" in item["issues"], "Unmeasured resources")
        elif reference["pooled"]["coverage"] >= limits["minimum_coverage"]:
            feasible.append((a, b))
    expected = None
    if feasible:
        a, b = feasible[0]
        expected = review_choice.choose(
            feasible, supported=a.cases, unsupported=b.cases, error_cost=price
        )["rule"]
    require(data["choice"] == expected, "Consumer disagreement")
    return {
        "receipt": seal(data),
        "choice": expected,
        "withhold_loss": data["withhold_loss"],
        "eligible": sum(not r["issues"] for r in data["options"].values()),
        "selected": data["options"].get(expected),
    }


def run():
    require(
        Path(planner.__file__).is_relative_to(Path(sys.prefix)), "Installed package"
    )
    pin = read(RESULTS / "delivery-hint.json")
    confirm_wheel(Path(sys.argv[1]), pin)
    require(tree(Path(planner.__file__).parent) == pin["package"], "Installed code")
    runs = {
        str(price): {"error_cost": price, "minimum_coverage": 0.30}
        for price in (1, 10, 50)
    }
    runs["low_coverage"] = {"error_cost": 10, "minimum_coverage": 0.01}
    runs["bounded"] = {**runs["10"], "max_p95_ms": 60000}
    return {
        "adapter": digest(Path(__file__)),
        "implementation": digest(Path(planner.__file__)),
        "reference": digest(Path(review_choice.__file__)),
        "wheel": pin["archive"],
        "network": network(),
        "inputs": {p: digest(RESULTS / p) for p in ("hint.json", "open-transfer.json")},
        "limits": runs,
        "populations": {
            k: {name: compare(pairs, limits) for name, limits in runs.items()}
            for k, pairs in populations()
        },
        "promotion": False,
        "scope": "Post hoc in-sample diagnostic. Historical populations and engines. Human review only. Resource ceiling checks use each population separately and reject missing measurements.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, allow_nan=False, indent=2))
