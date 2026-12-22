"""Recheck compact measurements of the paired critical decision trial."""

import json
import math
from pathlib import Path
from statistics import median

from check import HERE, digest, require
from matrix_proof import PLAN, ROOT, cases, receipt

from model_pool_mcp.qualification import seal

VIEWS = ("analyze", "pt", "en", "cli")


def checks():
    return [
        {
            "goal": "linear",
            "capability": "solve_linear",
            "method": "rational_substitution",
            "verified": True,
            "proposal_id": "e0",
            "verification_id": "e1",
        },
        {
            "goal": "constraints",
            "capability": "check_constraints",
            "method": "integer_substitution",
            "verified": True,
            "proposal_id": "e2",
            "verification_id": "e3",
        },
    ]


def score(records, problems, pin):
    expected = checks()
    for i, (r, (_, args, cells)) in enumerate(zip(records, problems, strict=True)):
        events, alerts, cost, price = args
        # The linear problem reduces to a quotient. The +1 control is fractional.
        missed, remainder = divmod(cost - alerts + events, price + 1)
        detected = events - missed
        require(
            not remainder
            and (detected, alerts - detected, missed) == cells
            and min(cells) >= 0,
            "Independent counts",
        )
        require(
            r["case"] == i
            and r["checks"] == seal(expected)
            and r["cells"] == seal(cells)
            and 0 < r["seconds"] < pin["case_seconds"]
            and set(r["traces"]) == set(VIEWS),
            "Trace mismatch",
        )
        for t in r["traces"].values():
            require(
                0 < t["ms"] <= 1000 * pin["policy"]["max_seconds"]
                and 0 < t["peak_kib"] <= 1024 * pin["policy"]["max_mib"],
                "Budget",
            )
    n = len(records)
    require(n == 23, "Evaluation population")
    times = {}
    for view in VIEWS:
        traces = [r["traces"][view] for r in records]
        elapsed = sorted(r["ms"] for r in traces)
        times[view] = {
            "p50_ms": median(elapsed),
            "p95_ms": elapsed[math.ceil(0.95 * n) - 1],
            "total_ms": sum(elapsed),
            "peak_worker_tree_kib": max(t["peak_kib"] for t in traces),
        }
    return {
        "series": n,
        "verified_responses": n * len(VIEWS),
        "checks_per_response": expected,
        "verified_decisions": n * len(VIEWS) * len(expected),
        "normal": n,
        "diagnostic": n,
        "preview": n,
        "budget_denied": n,
        "inconsistent_denied": n,
        "durations": times,
        "longest_case_s": max(r["seconds"] for r in records),
        "total_case_s": sum(r["seconds"] for r in records),
    }


def run():
    pin = json.loads(PLAN.read_text())
    require(receipt() == pin, "Environment changed")
    problems = cases()
    paths = [ROOT / f"case-{i}.json" for i in range(len(problems))]
    require(set(paths) == set(ROOT.glob("case-*.json")), "Missing receipts")
    reports = [json.loads(path.read_text()) for path in paths]
    return {
        "adapter": digest(Path(__file__)),
        "plan": digest(PLAN),
        "installation": digest(HERE / "results/offline-matrixproof.json"),
        "receipts": {p.name: digest(p) for p in paths},
        "results": score(reports, problems, pin),
        "promotion": False,
        "scope": "Successful trial assertions only. The 4 views repeat the same 23 problems. No model selection or independent data replication. p95 is nearest rank for execution durations, excluding client and CLI startup. Case duration includes preview and controls.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True, allow_nan=False))
