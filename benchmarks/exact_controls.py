"""Generated adversarial controls for exact decisions. No external examples."""

import asyncio
import json
import os
import random
import tempfile
import time
from collections import Counter
from itertools import product
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from m4_weekly import cli
from selection_stdio import ENV, LIMITS, PROMPTS, validate

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

SEED = 20261218
CONSTRAINTS = "check_constraints"
OPT = "optimize_selection"
ASK = {OPT: PROMPTS, CONSTRAINTS: ["Verifica as restrições", "Check the constraints"]}


def cases():
    rng = random.Random(SEED)
    for i in range(48):
        size = 5 + i % 8
        values = [rng.choice([0, 1, 7, 1000000]) for _ in range(size)]
        weights = [rng.choice([0, 0, 1, 3, 20000, 1000000]) for _ in range(size)]
        capacity = [0, 1, 4, 1000000][i % 4]
        yield OPT, {"values": values, "weights": weights, "capacity": capacity}
    for scale in [1, 2, 7, 1000000]:
        for bound in range(-2, 3):
            for floor in [bound, bound + 1]:
                yield (
                    CONSTRAINTS,
                    {
                        "matrix": [[0, 0], [scale, -scale], [-2, 2]],
                        "values": [1, scale * bound + scale - 1, -2 * floor],
                    },
                )
    for bound in range(-4, 4):
        yield CONSTRAINTS, {"matrix": [[0]], "values": [bound]}
    # These contradictions require more than two inequalities. Expect abstention.
    for i in range(4):
        yield (
            CONSTRAINTS,
            {"matrix": [[1, 0], [0, 1], [-1, -1]], "values": [i, 0, -1 - i]},
        )


def answer(cap, data):
    if cap == OPT:
        pairs = list(zip(data["weights"], data["values"], strict=True))
        return max(
            sum(v for bit, (_, v) in zip(mask, pairs, strict=True) if bit)
            for mask in product([0, 1], repeat=len(pairs))
            if sum(w for bit, (w, _) in zip(mask, pairs, strict=True) if bit)
            <= data["capacity"]
        )
    for xs in product(range(-6, 7), repeat=len(data["matrix"][0])):
        if all(
            sum(x * a for x, a in zip(xs, row, strict=True)) <= b
            for row, b in zip(data["matrix"], data["values"], strict=True)
        ):
            return "sat"
    return "unsat"


def check(out, cap, data, expected, refusal=None):
    ex = out["execution"]
    require(ex["generative_calls"] == ex["models_loaded"] == 0, "Non-exact")
    if refusal:
        require(
            out["status"] == "abstain"
            and out["error"]["code"] == refusal
            and not out.get("result")
            and not out.get("evidence")
            and out["failure_trace"]["code"] == refusal,
            "Unsafe refusal",
        )
        require(
            ex["steps_used"] == (2 if refusal == "unverified" else 0),
            "Failure accounting",
        )
        return
    require(out["status"] == "ok" and ex["steps_used"] == 2, "Unexpected refusal")
    if cap == OPT:
        require(validate(out, data) == expected, "Optimum")
        return
    result = out["result"]
    first, proof = out["evidence"]
    method = "integer_bounds" if expected == "unsat" else "integer_substitution"
    require(
        result["status"] == expected
        and result["verification"]["verified"] is True
        and result["verification"]["method"] == method
        and proof["capability"] == method
        and proof["depends_on"] == [first["id"]]
        and proof["id"] in out["result_evidence"]["constraints"],
        "Proof",
    )
    if expected == "sat":
        x = result["witness"]
        require(
            all(
                sum(a * v for a, v in zip(row, x, strict=True)) <= b
                for row, b in zip(data["matrix"], data["values"], strict=True)
            ),
            "Witness",
        )
    else:
        ids = result["verification"]["proof_rows"]
        require(
            all(type(i) is int and 0 <= i < len(data["matrix"]) for i in ids)
            and len(ids) in (1, 2)
            and answer(cap, {k: [v[i] for i in ids] for k, v in data.items()})
            == "unsat",
            "Contradiction",
        )


async def run():
    verify()
    inputs = list(cases())
    config = {
        "protocol": LOCK,
        "seed": SEED,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("check.py", "selection_stdio.py", "m4_weekly.py")
        },
        "engine": fingerprint(),
        "policy": LIMITS,
        "prompts": ASK,
        "inputs": seal(inputs),
        "case_seconds": 240,
        "scope": "Generated controls only. Enumerate all subsets and bounded witnesses in [-6,6]. All feasible systems generated have a solution in this box. PT/EN/CLI every eighth accepted control. Reduced budget for every case.",
    }
    report = {}
    async with server() as (session, _):
        caps = (await call(session, "capabilities", {}))["contracts"]
        require(
            caps[CONSTRAINTS]["verification_by_status"]["unsat"] == "integer_bounds",
            "Discovery",
        )
        for cap in (OPT, CONSTRAINTS):
            counts = Counter()
            times = []
            longest = 0
            for i, (_, data) in enumerate(r for r in inputs if r[0] == cap):
                start = time.monotonic()
                target = answer(cap, data)
                refusal = "unverified" if i >= 48 else None
                req = {"capabilities": [cap], "inputs": data, "policy": LIMITS}
                plan = await call(session, "preview", {"request": req})
                require(
                    plan["status"] == "preview"
                    and plan["planning"]["risk"] == "critical"
                    and not plan["execution"]["steps"],
                    "Plan",
                )
                tick = time.monotonic()
                out = await call(session, "analyze", {"request": req})
                times.append(time.monotonic() - tick)
                check(out, cap, data, target, refusal)
                counts[refusal or ("optimal" if cap == OPT else target)] += 1
                low = {**req, "policy": {**LIMITS, "max_steps": 1}}
                check(
                    await call(session, "analyze", {"request": low}),
                    cap,
                    data,
                    target,
                    "verification_budget",
                )
                counts["budget_abstentions"] += 1
                if i % 8 == 0 and not refusal:
                    for prompt in ASK[cap]:
                        other = await call(
                            session,
                            "ask",
                            {
                                "instruction": prompt,
                                "inputs": data,
                                "presentation": "diagnostic",
                                "policy": LIMITS,
                            },
                        )
                        check(other, cap, data, target)
                    check(await asyncio.to_thread(cli, req), cap, data, target)
                    counts["parity"] += 1
                longest = max(longest, time.monotonic() - start)
                require(longest < config["case_seconds"], "Deadline")
            times.sort()
            report[cap] = {
                "cases": len(times),
                "counts": counts,
                "seconds": sum(times),
                "p50": times[len(times) // 2],
                "p95": times[int(0.95 * len(times))],
                "case_max": longest,
            }
    require(fingerprint() == config["engine"], "Drift")
    return {"receipt": config, "results": report}


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, **ENV),
    ):
        print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
