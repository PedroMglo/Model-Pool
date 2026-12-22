"""Cross-check the review planner against explicit integer population mixtures."""

import json
import subprocess
import sys
from pathlib import Path

from check import HERE, digest, require
from clinc_transfer import group
from disconnected_trial import network
from hint_review import populations
from snips_records import records

from model_pool_mcp import review_selection as planner
from model_pool_mcp.qualification import seal

STORE = HERE.parent / "artifacts/benchmarks/experiments"
MAXIMA = (None, 20, 40, 60)
PRICES = (1, 10, 50)


def expected(pair, price, limit):
    a, b = pair
    n, m = a.cases, b.cases
    d = a.decisions
    false = round(b.score * m)
    require(b.score == false / m, "Unsupported count")
    observed = d.accepted + false
    wrong = observed - d.correct
    loss = wrong * price + n - d.accepted
    feasible = (
        10 * observed >= 3 * (n + m) and 100 * d.correct >= 98 * observed and loss < n
    )
    for p in range(limit + 1) if limit is not None else ():
        # Repeat the original supported rows m*(100-p) times and unsupported n*p times.
        accepted = d.accepted * m * (100 - p) + false * n * p
        good = d.correct * m * (100 - p)
        omissions = (n - d.accepted) * m * (100 - p)
        feasible &= (
            10 * accepted >= 3 * n * m * 100
            and 100 * good >= 98 * accepted
            and price * (accepted - good) + omissions < n * m * (100 - p)
        )
    return (loss, wrong, -d.correct, a.configuration) if feasible else None


def compare(pairs, price, limit):
    paths = [STORE / (r.key + ".json") for pair in pairs.values() for r in pair]
    limits = {"error_cost": price, "minimum_coverage": 0.30}
    if limit is not None:
        limits["max_unsupported_percent"] = limit
    result = planner.review_report(paths, limits)
    require(
        result["limits"].get("max_unsupported_percent") == limit
        and not result["promotion"],
        "Settings",
    )
    feasible = sorted(
        v for pair in pairs.values() if (v := expected(pair, price, limit)) is not None
    )
    passing = sorted(k for k, v in result["options"].items() if not v["issues"])
    require(
        passing == sorted(k[-1] for k in feasible)
        and result["choice"] == (feasible[0][-1] if feasible else None),
        "Planner mismatch",
    )
    if price == 10:
        cmd = [
            sys.executable,
            "-m",
            "model_pool_mcp.cli",
            "qualification",
            "--review",
            json.dumps(limits),
            *paths,
        ]
        row = subprocess.run(cmd, capture_output=True, check=True, timeout=60)
        require(not row.stderr and json.loads(row.stdout) == result, "CLI")
    return {
        "receipt": seal(result),
        "choice": result["choice"],
        "eligible": passing,
        "vetoes": {
            k: [x for x in v["issues"] if x.startswith("stress_")]
            for k, v in result["options"].items()
            if v["issues"] and all(x.startswith("stress_") for x in v["issues"])
        },
    }


def run():
    views = {}
    for name, pairs in [*populations(), ("snips.en", group(records()))]:
        views[name] = {
            str(w): {
                str(limit) if limit is not None else "observed": compare(
                    pairs, w, limit
                )
                for limit in MAXIMA
            }
            for w in PRICES
        }
    return {
        "adapter": digest(Path(__file__)),
        "implementation": digest(Path(planner.__file__)),
        "ledger": digest(HERE / "results/ledger.json"),
        "network": network(),
        "populations": views,
        "promotion": False,
        "scope": "Post hoc. Fixed class-conditional rates. Retain all observed gates. Coverage floor 30%. Compare the two endpoints to every integer percentage and verify the CLI at price 10. Populations and languages never pooled. No generalization inferred.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True, allow_nan=False))
