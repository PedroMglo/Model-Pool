"""An external consumer checks whether whole audio/video blocks fit a time budget."""

import asyncio
import json
import os
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from statistics import median
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from combined_bounds import CAP, ENV, LIMITS, cases, cli, earlier, validate
from disconnected_trial import network

from model_pool_mcp.contracts import Request
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

PLAN = HERE / "timeline-plan.json"


def schedule(lengths, capacity):
    """Integer start times. No overlaps, no cut, first start nonnegative."""
    n = len(lengths)
    require(2 <= n <= 32 and min(lengths) > 0, "Timeline")
    matrix, rhs = [[-1] + [0] * (n - 1)], [0]
    for i, duration in enumerate(lengths[:-1]):
        matrix.append([0] * i + [1, -1] + [0] * (n - i - 2))
        rhs.append(-duration)
    matrix.append([0] * (n - 1) + [1])
    rhs.append(capacity - lengths[-1])
    return {"matrix": matrix, "values": rhs}


def population():
    for key, data, _ in cases():
        if key == "cycle":
            yield "replay", data, "unsat"
    audio = json.loads((HERE / "ami-audio-files.json").read_text())
    for _, row in sorted(audio["files"].items()):
        count, tail = divmod(row["frames"], 4800000)
        lengths = [4800000] * count + ([tail] if tail else [])
        for loss in (0, 1):
            yield (
                "ami-" + row["split"],
                schedule(lengths, row["frames"] - loss),
                ("sat", "unsat")[loss],
            )
    video = json.loads((HERE / "ocw-packets.json").read_text())
    lengths = [round(row["duration"] * 1000000) for row in video["clips"]]
    for loss in (0, 1):
        data = schedule(lengths, sum(lengths) - loss)
        # Use starts relative to a fixed two-minute grid. The original last
        # bound exceeded 10^9. This invertible shift preserves every tick.
        data["values"] = [
            b - sum(a * j * 120000000 for j, a in enumerate(row))
            for row, b in zip(data["matrix"], data["values"], strict=True)
        ]
        yield "ocw", data, ("sat", "unsat")[loss]


def receipt():
    verify()
    trial = list(population())
    for _, data, _ in trial:
        Request(inputs=data, capabilities=[CAP], policy=LIMITS)
    return {
        "protocol": LOCK,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "timeline_constraints.py",
                "archive/timeline_initial.py.txt",
                "archive/timeline-initial.json",
                "archive/timeline_prior.py.txt",
                "archive/timeline-prior.json",
                "selection_stdio.py",
                "combined_bounds.py",
                "olm_review.py",
                "exact_controls.py",
                "disconnected_trial.py",
                "ami-audio-files.json",
                "ocw-packets.json",
                "results/q07-combined.json",
            )
        },
        "engine": fingerprint(),
        "inputs": seal(trial),
        "recovery": "Prior control interrupted before metrics persisted. Exclude all six replay and all 274 AMI controls. Only OCW had no prior inference. Both OCW variants use identical relative clocks.",
        "groups": dict(Counter(k for k, _, _ in trial)),
        "case_seconds": 240,
        "prompts": earlier.ASK[CAP],
        "policy": LIMITS,
        "consumer": ENV,
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "scope": "Diagnostic only. Six previous refusals. All AMI recordings in 300s blocks in frames. All OCW blocks in microseconds. Require a fitting order at exact total and infeasibility one unit below. Timelines derived from previously studied metadata. No variation of the original media or Q07 benchmarks. Preview and analyze all, ask PT/EN and CLI first pair per group. One step negative control per input.",
    }


async def run(arm):
    network()
    plan = json.loads(PLAN.read_text())
    pin = receipt()
    require(pin == plan[arm], "Drift")
    outputs = {}
    work = HERE.parent / "artifacts/benchmarks/v1" / ("timeline-records-" + arm)
    work.mkdir()
    async with server() as (client, protocol):
        contract = (await call(client, "capabilities", {}))["contracts"][CAP]
        require(
            ("negative cycle" in contract["unsat_limit"]) == (arm == "cycles"),
            "Revision",
        )
        for idx, (group, data, target) in enumerate(population()):
            if arm == "original" and group != "ocw":
                continue
            start = time.monotonic()
            req = {"capabilities": [CAP], "inputs": data, "policy": LIMITS}
            preview = await call(client, "preview", {"request": req})
            require(
                preview["status"] == "preview"
                and preview["planning"]["risk"] == "critical"
                and not preview["execution"]["steps"],
                "Plan",
            )
            tick = time.monotonic()
            out = await call(client, "analyze", {"request": req})
            elapsed = time.monotonic() - tick
            expect = target if out["status"] == "ok" else "unverified"
            require(expect == target or target == "unsat", "Refused feasible")
            validate(out, data, expect)
            ex = out["execution"]
            low = {**req, "policy": {**LIMITS, "max_steps": 1}}
            earlier.check(
                await call(client, "analyze", {"request": low}),
                CAP,
                data,
                None,
                "verification_budget",
            )
            rows = outputs.setdefault(group, [])
            audit = len(rows) < 2
            if audit:
                for q in pin["prompts"]:
                    validate(
                        await call(
                            client,
                            "ask",
                            {
                                "instruction": q,
                                "inputs": data,
                                "policy": LIMITS,
                                "presentation": "diagnostic",
                            },
                        ),
                        data,
                        expect,
                    )
                validate(await asyncio.to_thread(cli, req), data, expect)
            total = time.monotonic() - start
            require(total < pin["case_seconds"], "Deadline")
            rows.append(
                (
                    expect,
                    elapsed,
                    ex.get("peak_tree_rss_kib"),
                    total,
                    audit,
                    CAP
                    in (
                        ex["steps"]
                        or out.get("failure_trace", {}).get("charged_steps", [])
                    ),
                )
            )
            (work / f"{idx}.json").write_text(json.dumps(rows[-1]))
    require(pin == receipt(), "Final receipt")
    groups = {}
    for key, rows in outputs.items():
        costs = sorted(r[1] for r in rows)
        groups[key] = {
            "cases": len(rows),
            "answers": dict(Counter(r[0] for r in rows)),
            "seconds": sum(costs),
            "p50": median(costs),
            "first": rows[0][1],
            "p95": costs[(len(rows) * 95 - 1) // 100],
            "peak": max(r[2] for r in rows) if all(r[2] for r in rows) else None,
            "max_case": max(r[3] for r in rows),
            "parity": sum(r[4] for r in rows),
            "selected": sum(r[5] for r in rows),
            "budget_abstentions": len(rows),
        }
    network()
    return {"plan": digest(PLAN), "arm": arm, "protocol": protocol, "groups": groups}


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, **ENV),
    ):
        payload = receipt() if sys.argv[1] == "plan" else asyncio.run(run(sys.argv[1]))
        print(json.dumps(payload, indent=2, allow_nan=False))
