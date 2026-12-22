"""Two named MCP consumers replay disjoint real windows under two admission policies."""

import asyncio
import json
import sys
import time
from collections import Counter
from contextlib import AsyncExitStack
from pathlib import Path
from statistics import median

from check import HERE, digest, require
from context_migration import check_install
from isolation_probe import connect
from rate_trial import CAP, CRIT, PLAN, ROOT, energy, plan, seal, tasks, validate

LOCK = HERE / "rate-contention-plan.json"
REFERENCE = HERE / "results/rate-trial.json"
ARMS = {"immediate": 0, "wait": 1000}


async def series(name, rd, pairs, expected):
    times = []
    counts = [Counter(), Counter()]
    async with AsyncExitStack() as stack:
        sessions = []
        for j in range(2):
            env = {
                "MODEL_POOL_CONSUMER": f"rate-{j}",
                "MODEL_POOL_WAIT_MS": str(ARMS[name]),
                "MODEL_POOL_QUEUE_MS": "0",
            }
            session = await stack.enter_async_context(connect(env, [str(HERE.parent)]))
            admission = (await session.tool("capabilities"))["admission"]
            require(
                admission["wait_ms"] == ARMS[name] and admission["queue_ms"] == 0,
                "Admission",
            )
            sessions.append(session)

        async def submit(j, case, started):
            (origin, i, _, _), data = case
            ref = expected[f"{origin}-{i}"]["rateproof"]
            out = await sessions[j].tool(
                "analyze",
                request={"capabilities": [CAP], "inputs": data, "policy": CRIT},
            )
            elapsed = time.monotonic() - started
            require(elapsed < CRIT["max_seconds"], "Client deadline")
            if out["status"] == "ok":
                require(
                    seal(validate(out, data["values"], True)) == ref["estimate"]
                    and seal(out["result"]["verification"]) == ref["proof"],
                    "Incorrect assignment",
                )
                counts[j]["verified"] += 1
                times.append(elapsed)
            else:
                require(
                    out["error"]["code"] == "busy"
                    and not {"result", "operations", "evidence"} & out.keys()
                    and not out["execution"]["steps_used"],
                    "Unexpected refusal",
                )
                counts[j]["busy"] += 1

        begin = time.monotonic()
        for i, pair in enumerate(pairs):
            start = time.monotonic()
            await asyncio.gather(
                *(submit(j, pair[j ^ rd ^ (i % 2)], start) for j in (0, 1))
            )
        seconds = time.monotonic() - begin
    return {
        "arm": name,
        "round": rd,
        "clients": counts,
        "seconds": seconds,
        "verified_median": median(times),
        "verified_max": max(times),
    }


async def run(cases):
    expected = json.loads(REFERENCE.read_bytes())["outcomes"]
    ordered = sorted(cases, key=lambda c: (sum(c[1]["values"]), c[0]))
    pairs = list(zip(ordered[:16], ordered[16:][::-1], strict=True))
    require(len(pairs) == 16, "Window count")
    return [
        await series(name, rd, pairs, expected)
        for rd, order in enumerate((("immediate", "wait"), ("wait", "immediate")))
        for name in order
    ]


if __name__ == "__main__":
    cases = [(key, data) for key, data in tasks(energy.load()) if key[2] == CAP]
    spec = plan(cases)
    require(spec == json.loads(PLAN.read_bytes()), "Meter replay")
    files = check_install(
        ROOT / "rateproof/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl",
        spec["wheels"]["rateproof"],
    )
    pin = {
        "protocol": spec["protocol"],
        "network": spec["network"],
        "files": files,
        "meter": digest(PLAN),
        "reference": digest(REFERENCE),
        "adapter": digest(Path(__file__)),
        "client": digest(HERE / "isolation_probe.py"),
        "wait_ms": ARMS,
        "scope": "Two named clients sharing a store, 16 pairs of simultaneous critical calls in each arm. Reverse arms and assignments in round two. No retries. Verify each estimate and proof against the serial replay. Count busy only if no result and no work. Diagnostic, no promotion.",
    }
    if sys.argv[1:] == ["pin"]:
        with LOCK.open("x") as f:
            print(json.dumps(pin, indent=2), file=f)
    else:
        require(json.loads(LOCK.read_bytes()) == pin, "Admission plan")
        print(
            json.dumps(
                {"plan": digest(LOCK), "series": asyncio.run(run(cases))}, indent=2
            )
        )
