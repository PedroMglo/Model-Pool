"""Audit critical aggregation against a second CSV parser on an unmodified open file."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import AsyncExitStack
from pathlib import Path
from statistics import median
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from wheel_inventory import ENV, OTHER, POLICY, PROMPTS, command, peak, refusal

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts/benchmarks/v1/airport"
DATA = BASE / "airports.csv"
PLAN = HERE / "airport-plan.json"
SHA = "d8a9cee539e81664fd926483579c010b4d0f861da198e9b13f66f2938a931f89"
REV = "d1f7235c9ac8b4356cc8626fd2d70604a241a25a"


def reference():
    require(digest(DATA) == SHA, "Data changed")
    return json.loads(
        subprocess.check_output(
            [
                str(BASE.parent / "Q05/reader/bin/python"),
                str(HERE / "airport_reference.py"),
                str(DATA),
            ],
            timeout=30,
        )
    )


def receipt(ref):
    verify()
    require(len(ref["queries"]) == 17 and ref["entries"] == 86582, "Population")
    return {
        "protocol": LOCK,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "airport_inventory.py",
                "airport_reference.py",
                "wheel_inventory.py",
                "check.py",
                "isolation_probe.py",
                "disconnected_trial.py",
            )
        },
        "dataset": SHA,
        "revision": REV,
        "license": "Public Domain",
        "source": f"https://raw.githubusercontent.com/davidmegginson/ourairports-data/{REV}/airports.csv",
        "engine": fingerprint(),
        "admission": ENV,
        "other": OTHER,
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
        "partition": seal([r["equals"] for r in ref["queries"]]),
        "reference": seal(ref),
        "arrow": ref["reader"],
        "entries": ref["entries"],
        "cases": 17,
        "policy": POLICY,
        "case_seconds": 240,
        "prompts": PROMPTS,
        "scope": "All rows, every continent, every type and each scheduled service flag separately. One connected group. Count by iso_country with unique id. Overlapping queries. No tuning. Unmodified CSV. No aviation use.",
        "audit": "Preview, analyze and automatic PT/EN with CLI on all. Two stdio identities, one shared empty store in isolated network. Verify recount, wrong consumer, exclusion, step limit, wrong coverage and revocation. Check stderr and RPC markers. Measure main Linux VmHWM and wall time.",
    }


def validate(out, query, n):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["steps"] == ["stats"]
        and ex["steps_used"] == 2
        and ex["generative_calls"] == ex["models_loaded"] == 0,
        "Execution",
    )
    result = out["result"]
    first, proof = out["evidence"]
    require(
        first["capability"] == "stats"
        and proof["capability"] == "integer_table_recount"
        and proof["depends_on"] == [first["id"]]
        and proof["id"] in out["result_evidence"]["stats"]
        and result["verification"]
        == {"method": "integer_table_recount", "verified": True},
        "Critical trace",
    )
    expected = [{"key": [k], "count": v} for k, v in sorted(query["counts"].items())]
    require(
        result["scanned"] == n
        and result["matched"] == sum(query["counts"].values()) > 0
        and result["group_by"] == ["iso_country"]
        and result["groups"] == expected,
        "Arrow disagreement",
    )
    return result


async def query_case(main, peer, private, query, n):
    start = time.monotonic()
    spec = {"equals": query["equals"], "group_by": ["iso_country"], "unique_by": "id"}
    token = grant(DATA, ttl=240)["file_ref"]
    private.append(token)
    common = {"file_ref": token, "inputs": {"table_summary": spec}, "policy": POLICY}
    req = dict(common, capabilities=["stats"])
    try:
        plan = await main.tool("preview", request=req)
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["graph"][-1]["capability"] == "integer_table_recount",
            "Preview",
        )
        refusal(await peer.tool("analyze", request=req), "invalid_reference")
        times = {}
        for arm in ["analyze", *PROMPTS]:
            tick = time.monotonic()
            if arm == "analyze":
                answer = await main.tool("analyze", request=req)
            else:
                answer = await main.tool("ask", instruction=PROMPTS[arm], **common)
            times[arm] = time.monotonic() - tick
            result = validate(answer, query, n)
            if arm == "analyze":
                primary = result
            else:
                require(primary == result, "Parity")
        require(validate(command(req, private), query, n) == primary, "CLI")
        for constraint, code in [
            ({"exclude": ["stats"]}, "excluded"),
            ({"max_steps": 1}, "verification_budget"),
        ]:
            refusal(
                await main.tool(
                    "analyze", request=dict(req, policy={**POLICY, **constraint})
                ),
                code,
            )
        wrong = dict(spec, expected_matches=primary["matched"] + 1)
        refusal(
            await main.tool(
                "analyze", request=dict(req, inputs={"table_summary": wrong})
            ),
            "coverage_conflict",
        )
    finally:
        revoke(token)
    refusal(await main.tool("analyze", request=req), "invalid_reference")
    elapsed = time.monotonic() - start
    mem = peak(main)
    require(
        elapsed < 240
        and max(times.values()) < POLICY["max_seconds"]
        and 0 < mem <= POLICY["max_mib"] * 1024,
        "Budget",
    )
    return {
        "times": times,
        "elapsed": elapsed,
        "peak": mem,
        "matched": primary["matched"],
        "groups": len(primary["groups"]),
    }


async def run(root, logs, ref):
    pin = receipt(ref)
    require(pin == json.loads(PLAN.read_text()), "Plan")
    network()
    work = BASE / "cases"
    work.mkdir()
    private = [str(root), str(DATA), "wikipedia_link", "latitude_deg"]
    records = []
    async with AsyncExitStack() as stack:
        launch = asyncio.create_subprocess_exec

        async def logged(*args, **kwargs):
            return await launch(*args, stderr=logs, **kwargs)

        with patch.object(asyncio, "create_subprocess_exec", logged):
            main = await stack.enter_async_context(connect(ENV, private))
            peer = await stack.enter_async_context(connect(OTHER, private))
        for client, settings in [(main, ENV), (peer, OTHER)]:
            info = await client.tool("capabilities")
            require(
                info["admission"]["minimum_risk"] == "critical"
                and info["admission"]["exclude"] == [settings["MODEL_POOL_EXCLUDE"]]
                and "table_summary" in info["contracts"]["stats"],
                "Admission",
            )
        for idx, query in enumerate(ref["queries"]):
            result = await query_case(main, peer, private, query, ref["entries"])
            records.append(result)
            (work / f"{idx}.json").write_text(json.dumps(result))
    logs.seek(0)
    raw = logs.read()
    require(raw and not any(k.encode() in raw for k in private), "Log disclosure")
    require(
        not any((root / "models").glob("**/*")) and pin == receipt(reference()), "Drift"
    )
    network()
    timing = {}
    for arm in ["analyze", *PROMPTS]:
        costs = [r["times"][arm] for r in records]
        timing[arm] = {
            "first": costs[0],
            "p50": median(costs),
            "p95": sorted(costs)[(95 * len(costs) - 1) // 100],
            "total": sum(costs),
            "max": max(costs),
        }
    return {
        "receipt": pin,
        "seal": seal(records),
        "completed": len(records),
        "verified_per_arm": len(records),
        "timing": timing,
        "peak": max(r["peak"] for r in records),
        "max_case": max(r["elapsed"] for r in records),
        "controls_per_type": len(records),
        "cli_equal": len(records),
        "stderr_bytes": len(raw),
        "country_groups": [r["groups"] for r in records],
        "matched": [r["matched"] for r in records],
        "zero_observed": [
            "marker_disclosures",
            "generative_calls",
            "models",
            "forbidden_steps",
            "weight_downloads",
            "empty_successes",
            "budget_violations",
        ],
    }


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as temp,
        tempfile.TemporaryFile() as logs,
        patch.dict(os.environ, MODEL_POOL_HOME=temp, XDG_RUNTIME_DIR=temp, **ENV),
    ):
        ref = reference()
        data = (
            receipt(ref)
            if sys.argv[1] == "plan"
            else asyncio.run(run(Path(temp), logs, ref))
        )
        print(json.dumps(data, indent=2, allow_nan=False))
