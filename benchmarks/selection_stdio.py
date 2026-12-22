"""First stdio pass on the remaining KPLIB cases, using server-enforced checks."""

import asyncio
import json
import math
import os
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from m4_weekly import cli
from selection_review import REV, ROOT, greedy, inventory

from model_pool_mcp.policy import fingerprint

ORIGINAL = HERE / "results/q07-selection.json"
WORK = ROOT / "stdio"
LIMITS = {
    "risk": "standard",
    "max_steps": 2,
    "max_seconds": 30,
    "max_mib": 2048,
    "max_threads": 1,
}
PROMPTS = ["Otimiza a seleção", "Optimize selection"]
ENV = {
    "MODEL_POOL_CONSUMER": "selection",
    "MODEL_POOL_MIN_RISK": "critical",
    "MODEL_POOL_MAX_STEPS": "2",
}


def freeze():
    verify()
    groups, excluded, seal = inventory()
    prior = json.loads(ORIGINAL.read_text())
    require(
        prior["receipt"]["inventory"] == seal
        and prior["receipt"]["git_revision"] == REV
        and prior["receipt"]["evaluator"] == digest(HERE / "selection_review.py")
        and prior["excluded"] == excluded,
        "Source",
    )
    remaining = {}
    for k, items in groups.items():
        first = prior["groups"][k]["stdio"]
        require(
            first["id"] == min(items)[0] and first["status"] == "ok", "First pass"
        )
        remaining[k] = sorted(items)[1:]
    require(
        len(remaining) == 48 and all(len(v) == 99 for v in remaining.values()), "Groups"
    )
    return remaining, {
        "protocol": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("check.py", "selection_review.py", "m4_weekly.py")
        },
        "previous": digest(ORIGINAL),
        "inventory": seal,
        "policy": LIMITS,
        "effective_risk": "critical",
        "prompts": PROMPTS,
        "case_seconds": 240,
        "scope": "KPLIB cases already studied in component trials. Exclude first stdio case of each group. All remaining cases via preview and analyze. First remaining case per group also PT/EN/CLI.",
        "criterion": "Verified optimum via CP-SAT and independent dynamic program. Original greedy control. Any abstention or failure remains in denominator.",
    }


def validate(out, inputs):
    result = out["result"]
    ex = out["execution"]
    require(
        result["status"] == "OPTIMAL"
        and result["verification"] == {"method": "knapsack_dp", "verified": True}
        and ex["models_loaded"] == ex["generative_calls"] == 0
        and ex["steps_used"] == 2,
        "Unverified critical decision",
    )
    source, proof = out["evidence"]
    require(
        source["capability"] == "optimize_selection"
        and proof["capability"] == "knapsack_dp"
        and proof["depends_on"] == [source["id"]]
        and proof["id"] in out["result_evidence"]["optimize"],
        "Trace",
    )
    selected = result["selected"]
    require(
        len(set(selected)) == len(selected)
        and all(type(i) is int and 0 <= i < len(inputs["weights"]) for i in selected)
        and sum(inputs["weights"][i] for i in selected) <= inputs["capacity"]
        and sum(inputs["values"][i] for i in selected) == result["total_value"],
        "Infeasible",
    )
    return result["total_value"]


async def run_case(session, capacity, items, audit):
    start = time.monotonic()
    fields = {"values": items[::2], "weights": items[1::2], "capacity": capacity}
    control = greedy(capacity, fields["values"], fields["weights"])
    req = {"capabilities": ["optimize_selection"], "inputs": fields, "policy": LIMITS}
    plan = await call(session, "preview", {"request": req})
    require(
        plan["status"] == "preview"
        and not plan["execution"]["steps"]
        and plan["planning"]["risk"] == "critical",
        "Risk admission",
    )
    tick = time.monotonic()
    out = await call(session, "analyze", {"request": req})
    seconds = time.monotonic() - tick
    result = {"seconds": seconds, "status": out["status"], "parity": []}
    if out["status"] == "ok":
        value = validate(out, fields)
        require(value >= control, "Control")
        result["gap"] = value - control
        result["peak"] = out["execution"]["peak_tree_rss_kib"]
        if audit:
            for prompt in PROMPTS:
                other = await call(
                    session,
                    "ask",
                    {
                        "instruction": prompt,
                        "inputs": fields,
                        "policy": LIMITS,
                        "presentation": "diagnostic",
                    },
                )
                result["parity"].append(
                    other["status"] == "ok" and validate(other, fields) == value
                )
            other = await asyncio.to_thread(cli, req)
            result["parity"].append(
                other["status"] == "ok" and validate(other, fields) == value
            )
    else:
        require(
            out["status"] in ("error", "abstain") and not out.get("result"),
            "Unknown state",
        )
        result["error"] = out["error"]["code"]
    result["elapsed"] = time.monotonic() - start
    return result


async def run(probe):
    if not probe:
        groups, pin = freeze()
        WORK.mkdir()
        (WORK / "receipt.json").write_text(json.dumps(pin, sort_keys=True))
    async with server() as (session, _):
        caps = await call(session, "capabilities", {})
        require(caps["admission"]["minimum_risk"] == "critical", "Discovery")
        if probe:
            return await run_case(session, 2, [3, 1, 4, 2], True)
        for j, (group, items) in enumerate(sorted(groups.items())):
            for i, (path, c, values) in enumerate(items):
                with (WORK / f"case-{j:02}-{i:02}.json").open("x") as f:
                    row = await run_case(session, c, values, i == 0)
                    require(row["elapsed"] <= pin["case_seconds"], "Cost")
                    json.dump([group, path, row], f, allow_nan=False)
    require(freeze() == (groups, pin), "Drift")
    files = sorted(p for p in WORK.glob("*.json") if p.name != "receipt.json")
    hashes = {p.name: digest(p) for p in files}
    seal = WORK / "sealed.json"
    seal.write_text(json.dumps(hashes, sort_keys=True))
    observed = {}
    for path in files:
        require(digest(path) == hashes[path.name], "Changed observation")
        group, name, row = json.loads(path.read_text())
        require(name not in observed and group == name.rsplit("/", 1)[0], "Identity")
        observed[name] = row
    require(set(observed) == {p for g in groups.values() for p, _, _ in g}, "Coverage")
    costs = sorted(r["seconds"] for r in observed.values())
    summaries = {}
    for k, v in groups.items():
        outcomes = [observed[p] for p, _, _ in v]
        gaps = [r["gap"] for r in outcomes if "gap" in r]
        summaries[k] = {
            "cases": len(v),
            "verified": len(gaps),
            "greedy_exact": gaps.count(0),
            "gap_sum": sum(gaps),
            "parity": outcomes[0]["parity"],
        }
    return {
        "receipt": pin,
        "sealed": digest(seal),
        "groups": summaries,
        "statuses": Counter(r["status"] for r in observed.values()),
        "errors": Counter(r["error"] for r in observed.values() if "error" in r),
        "seconds": sum(costs),
        "p50": costs[len(costs) // 2],
        "p95": costs[math.ceil(0.95 * len(costs)) - 1],
        "peak_kib": max(r.get("peak", 0) for r in observed.values()),
        "case_max": max(r["elapsed"] for r in observed.values()),
    }


if __name__ == "__main__":
    require(sys.argv[1:] in (["probe"], ["trial"]), "Mode")
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, **ENV),
    ):
        print(
            json.dumps(
                asyncio.run(run(sys.argv[1] == "probe")), indent=2, allow_nan=False
            )
        )
