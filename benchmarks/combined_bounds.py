"""Descriptive diagnostic for the integer verifier. No changes to Q07 scoring."""

import asyncio
import json
import math
import os
import tempfile
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import exact_controls as earlier
from check import HERE, LOCK, call, digest, require, server, verify
from olm_review import cli
from selection_stdio import ENV, LIMITS

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

CAP = earlier.CONSTRAINTS


def cases():
    for _, data in list(earlier.cases())[-4:]:
        yield "replay", data, "unsat"
    for i in range(24):
        n = 2 + i % 6
        matrix, rhs, goal = [], [], []
        minimum = 0
        for j in range(n):
            sign = 1 if (i + j) % 3 else -1
            scale = i + j + 2
            limit = (2 * i + j) % 7 - 3
            row = [0] * n
            row[j] = sign * scale
            matrix.append(row)
            rhs.append(scale * limit + scale - 1)
            weight = j + 1
            goal.append(-sign * weight)
            minimum -= limit * weight
        for outcome, bound in (("sat", minimum), ("unsat", minimum - 1)):
            data = {"matrix": [goal, *matrix], "values": [bound, *rhs]}
            yield "new", data, outcome
    for n in range(3, 9):
        rows = []
        for j in range(n):
            row = [0] * n
            row[j] = 1
            row[(j + 1) % n] = -1
            rows.append(row)
        yield "cycle", {"matrix": rows, "values": [-1] + [0] * (n - 1)}, "unverified"


def verify_sum(data, proof):
    rows = proof["proof_rows"]
    factors = proof["proof_multipliers"]
    require(len(rows) == len(set(rows)) >= 3, "Distinct rows")
    total = [0] * len(data["matrix"][0])
    limit = 0
    for i, count in zip(rows, factors, strict=True):
        require(
            type(i) is int
            and 0 <= i < len(data["matrix"])
            and type(count) is int
            and count > 0,
            "Factor",
        )
        coeffs = data["matrix"][i]
        divisor = math.gcd(*coeffs)
        for j, a in enumerate(coeffs):
            total[j] += count * (a // divisor)
        limit += count * (data["values"][i] // divisor)
    require(not any(total) and limit < 0, "Certificate")


def validate(out, data, target):
    if target == "unverified":
        earlier.check(out, CAP, data, None, target)
    elif target == "sat":
        earlier.check(out, CAP, data, target)
    else:
        ex = out["execution"]
        result = out["result"]
        proof = result["verification"]
        first, second = out["evidence"]
        require(
            out["status"] == "ok"
            and result["status"] == "unsat"
            and result["witness"] is None
            and proof["verified"]
            and proof["method"] == second["capability"] == "integer_bounds"
            and ex["models_loaded"] == ex["generative_calls"] == 0
            and ex["steps_used"] == 2
            and second["depends_on"] == [first["id"]]
            and second["id"] in out["result_evidence"]["constraints"],
            "Proof",
        )
        verify_sum(data, proof)


async def run():
    verify()
    trial = list(cases())
    config = {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "exact_controls.py",
                "olm_review.py",
                "selection_stdio.py",
            )
        },
        "source": digest(HERE / "results/q07-controls.json"),
        "engine": fingerprint(),
        "inputs": seal(trial),
        "case_seconds": 240,
        "prompts": earlier.ASK[CAP],
        "policy": LIMITS,
        "minimum_risk": "critical",
        "scope": "Generated only. Replay four refusals, 24 new pairs at an attainable integer minimum and one unit below, six impossible cycles outside scope. Validate sums or witnesses. Check one-step refusal on every input. PT, EN and CLI on all replay, first two pairs and first cycle.",
    }
    groups = {k: Counter() for k in ("replay", "new", "cycle")}
    longest = 0
    async with server() as (client, _):
        contract = (await call(client, "capabilities", {}))["contracts"][CAP]
        require("proof_multipliers" in contract["unsat_limit"], "Discovery")
        for idx, (key, data, target) in enumerate(trial):
            start = time.monotonic()
            req = {"capabilities": [CAP], "inputs": data, "policy": LIMITS}
            preview = await call(client, "preview", {"request": req})
            require(
                preview["status"] == "preview"
                and preview["planning"]["risk"] == "critical"
                and not preview["execution"]["steps"],
                "Plan",
            )
            validate(await call(client, "analyze", {"request": req}), data, target)
            groups[key][target] += 1
            low = {**req, "policy": {**LIMITS, "max_steps": 1}}
            earlier.check(
                await call(client, "analyze", {"request": low}),
                CAP,
                data,
                None,
                "verification_budget",
            )
            groups[key]["budget_abstentions"] += 1
            if idx < 8 or idx == 52:
                for q in config["prompts"]:
                    validate(
                        await call(
                            client,
                            "ask",
                            {
                                "instruction": q,
                                "inputs": data,
                                "presentation": "diagnostic",
                                "policy": LIMITS,
                            },
                        ),
                        data,
                        target,
                    )
                validate(await asyncio.to_thread(cli, req), data, target)
                groups[key]["parity"] += 1
            longest = max(longest, time.monotonic() - start)
            require(longest < config["case_seconds"], "Deadline")
    require(config["engine"] == fingerprint(), "Drift")
    return {"receipt": config, "groups": groups, "max_case_seconds": longest}


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, **ENV),
    ):
        print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
