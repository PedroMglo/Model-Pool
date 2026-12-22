"""Audit the first KPLIB case per group without changing the historical ledger."""

import asyncio
import json
import math
import os
import sys
import time
from pathlib import Path
from statistics import median

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from selection_review import greedy, inventory
from selection_stdio import ENV, LIMITS, ORIGINAL, validate

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

PLAN = HERE / "selection-trace-plan.json"
TAIL = HERE / "results/q07-stdio.json"
ROOT = HERE.parent / "artifacts/benchmarks/v1/visiondeps/kplib"
CHECK = {
    "goal": "optimize",
    "capability": "optimize_selection",
    "method": "knapsack_dp",
    "verified": True,
    "proposal_id": "e0",
    "verification_id": "e1",
}


def first_gap(group, rest):
    require(
        group["cases"] == group["verified"] == 100
        and rest["cases"] == rest["verified"] == 99,
        "Incomplete group",
    )
    total = group["mean_greedy_gap"] * 100
    gap = round(total) - rest["gap_sum"]
    require(
        abs(total - round(total)) < 1e-6
        and type(rest["gap_sum"]) in (int, float)
        and gap == round(gap)
        and gap >= 0
        and group["greedy_exact"] - rest["greedy_exact"] == int(gap == 0),
        "Inconsistent greedy totals",
    )
    return int(gap)


def population():
    groups, excluded, checksum = inventory()
    full, tail = [json.loads(p.read_text()) for p in (ORIGINAL, TAIL)]
    require(
        full["excluded"] == excluded
        and tail["receipt"]["previous"] == digest(ORIGINAL)
        and full["receipt"]["inventory"] == tail["receipt"]["inventory"] == checksum
        and tail["receipt"]["protocol"] == LOCK
        and tail["receipt"]["adapter"] == digest(HERE / "selection_stdio.py")
        and len(groups) == 48
        and set(full["groups"]) == set(tail["groups"]) == set(groups),
        "Inventory",
    )
    rows = []
    for key, group in sorted(groups.items()):
        prior = full["groups"][key]
        path, capacity, items = min(group)
        require(
            len(group) == 100
            and path == prior["stdio"]["id"]
            and prior["stdio"]["status"] == "ok",
            "Partition",
        )
        fields = {"capacity": capacity, "values": items[::2], "weights": items[1::2]}
        control = greedy(capacity, fields["values"], fields["weights"])
        rows.append((path, fields, control, first_gap(prior, tail["groups"][key])))
    return rows


def receipt(rows):
    verify()
    require(all(os.environ[k] == v for k, v in ENV.items()), "Policy")
    return {
        "engine": fingerprint(),
        "protocol": LOCK,
        "network": network(),
        "policy": LIMITS,
        "settings": ENV,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "selection_review.py",
                "selection_stdio.py",
                "check.py",
                "disconnected_trial.py",
            )
        },
        "history": [digest(ORIGINAL), digest(TAIL)],
        "population": seal(rows),
        "scope": "Diagnostic only. First historical stdio case of every KPLIB group. No retry. No change to historical results.",
        "criterion": "Critical preview and one-step refusal, then analyze with two steps. Require linked independent verification, feasible solution and the old optimum inferred by subtracting 99 gaps from the total for 100. No model loads or generation.",
        "case_seconds": 240,
    }


def audit(row, record):
    path, fields, control, gap = row
    require(
        record["case"] == seal(path) and 0 < record["seconds"] <= 240,
        "Identity or timeout",
    )
    pre, denied, out = (record[k] for k in ("preview", "denied", "result"))
    require(
        pre["status"] == "preview" and pre["planning"]["risk"] == "critical", "Preview"
    )
    require(
        denied["status"] == "abstain"
        and denied["error"]["code"]
        == denied["failure_trace"]["code"]
        == "verification_budget"
        and not denied["failure_trace"]["charged_steps"]
        and denied["failure_trace"]["worker_attempts"] == 0
        and not {"operations", "result", "evidence", "result_evidence"} & denied.keys(),
        "Refusal",
    )
    for r in (pre, denied):
        ex = r["execution"]
        require(
            ex["steps_used"] == ex["models_loaded"] == ex["generative_calls"] == 0
            and "critical_checks" not in ex,
            "Unexpected execution",
        )
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["critical_checks"] == [CHECK]
        and ex["critical_checks"][0]["verified"] is True
        and out["result"]["verification"]["verified"] is True
        and out["result_evidence"] == {"optimize": ["e0", "e1"]}
        and [ev["id"] for ev in out["evidence"]] == ["e0", "e1"]
        and validate(out, fields) == control + gap,
        "Verification or reference mismatch",
    )
    require(
        0 < ex["elapsed_ms"] <= LIMITS["max_seconds"] * 1000
        and 0 < ex["peak_tree_rss_kib"] <= LIMITS["max_mib"] * 1024,
        "Budget",
    )
    return ex["elapsed_ms"], ex["peak_tree_rss_kib"]


async def run(rows):
    ROOT.mkdir(mode=0o700)
    async with server() as (session, _):
        for i, (path, fields, _, _) in enumerate(rows):
            start = time.monotonic()
            req = {
                "inputs": fields,
                "capabilities": ["optimize_selection"],
                "policy": LIMITS,
            }
            limited = {**req, "policy": {**LIMITS, "max_steps": 1}}
            record = {
                "case": seal(path),
                "preview": await call(session, "preview", {"request": req}),
                "denied": await call(session, "analyze", {"request": limited}),
                "result": await call(session, "analyze", {"request": req}),
            }
            record["seconds"] = time.monotonic() - start
            with (ROOT / f"{i:02}.json").open("x") as stream:
                json.dump(record, stream, allow_nan=False)


def report(rows):
    files = [ROOT / f"{i:02}.json" for i in range(len(rows))]
    require(set(files) == set(ROOT.glob("*.json")), "Incomplete receipts")
    hashes = [digest(p) for p in files]
    records = [json.loads(p.read_text()) for p in files]
    times, peaks = zip(
        *(audit(row, record) for row, record in zip(rows, records, strict=True)),
        strict=True,
    )
    require(hashes == [digest(p) for p in files], "Receipt drift")
    return {
        "plan": digest(PLAN),
        "receipts": seal(hashes),
        "verified": len(rows),
        "denied": len(rows),
        "preview": len(rows),
        "check": CHECK,
        "greedy_exact": sum(r[-1] == 0 for r in rows),
        "peak_kib": max(peaks),
        "p50_ms": median(times),
        "p95_ms": sorted(times)[math.ceil(0.95 * len(times)) - 1],
        "total_ms": sum(times),
        "max_case_seconds": max(r["seconds"] for r in records),
    }


if __name__ == "__main__":
    rows = population()
    pin = receipt(rows)
    if sys.argv[1:] == ["--pin"]:
        with PLAN.open("x") as stream:
            print(json.dumps(pin, indent=2, sort_keys=True), file=stream)
    else:
        require(
            sys.argv[1:] in ([], ["--run"]) and json.loads(PLAN.read_text()) == pin,
            "Plan",
        )
        if sys.argv[1:]:
            asyncio.run(run(rows))
        output = report(rows)
        require(receipt(population()) == pin, "Drift")
        print(json.dumps(output, indent=2, sort_keys=True, allow_nan=False))
