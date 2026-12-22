"""Audit rollout inventory queries without importing or extracting any wheel."""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import AsyncExitStack
from pathlib import Path
from statistics import median
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

PINS = HERE / "local-cpu312.txt"
PLAN = HERE / "wheel-inventory-plan.json"
BASE = HERE.parent / "artifacts/benchmarks/v1/wheel-inventory"
POLICY = {"max_seconds": 20, "max_mib": 1024, "max_threads": 1, "max_steps": 2}
ENV = {
    "MODEL_POOL_CONSUMER": "inventory",
    "MODEL_POOL_MIN_RISK": "critical",
    "MODEL_POOL_EXCLUDE": "embed",
}
OTHER = {
    "MODEL_POOL_CONSUMER": "separate",
    "MODEL_POOL_MIN_RISK": "critical",
    "MODEL_POOL_EXCLUDE": "classify",
}
PROMPTS = {"pt": "Calcula as estatísticas", "en": "Calculate statistics"}
SPEC = {"group_by": ["kind"], "sum_column": "bytes", "unique_by": "id"}
MARK = "private_inventory_payload_9fe1"


def wheels(folder):
    expected = {line.split("sha256:")[1] for line in PINS.read_text().splitlines()}
    found = {}
    for path in folder.glob("*.whl"):
        with path.open("rb") as stream:
            sha = hashlib.file_digest(stream, "sha256").hexdigest()
        require(sha in expected and sha not in found, "Unexpected archive")
        found[sha] = path
    require(len(found) == 130 and found.keys() == expected, "Incomplete lock")
    return sorted(found.items())


def entries(path):
    with ZipFile(path) as wheel:
        items = [i for i in wheel.infolist() if not i.is_dir()]
        require(
            0 < len(items) <= 100000
            and len(set(i.filename for i in items)) == len(items),
            "Members",
        )
        return [
            ("metadata" if ".dist-info/" in i.filename else "payload", i.file_size)
            for i in items
        ]


def receipt(files):
    verify()
    return {
        "protocol": LOCK,
        "dataset": digest(PINS),
        "partition": seal([sha for sha, _ in files]),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "wheel_inventory.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
            )
        },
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
        "policy": POLICY,
        "case_seconds": 240,
        "prompts": PROMPTS,
        "spec": SPEC,
        "cases": len(files),
        "entries": sum(len(entries(p)) for _, p in files),
        "scope": "Entire offline CPython 3.12 project dependency lock. First evaluation of grouped byte accounting on archive metadata. One connected population, no tuning. Payload and .dist-info counts and sums of advertised uncompressed sizes. Omit directories. No claim about installed or recoverable space.",
        "audit": "Every case via two isolated stdio clients. Preview, analyze, automatic PT/EN, CLI. Require exact independent totals per group and a chained integer recount. Check cross-consumer grant, revoked grant, explicit exclusion, one step and wrong expected count. Fail closed on any invalid status, marker in response or stderr, forbidden step, model, missing evidence, network route, weight file or exceeded budget. Linux server VmHWM. No general privacy claim.",
    }


def check_response(out, rows):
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
    counts = Counter(k for k, _ in rows)
    expected = [
        {
            "key": [k],
            "count": n,
            "sum": str(sum(amount for group, amount in rows if group == k)),
        }
        for k, n in sorted(counts.items())
    ]
    require(
        result["scanned"] == result["matched"] == len(rows) > 0
        and result["groups"] == expected
        and result["group_by"] == SPEC["group_by"]
        and result["sum_column"] == SPEC["sum_column"],
        "Mismatch",
    )
    return result


def refusal(out, code):
    ex = out["execution"]
    require(
        out["status"] in ("error", "abstain")
        and out["error"]["code"] == code
        and ex["models_loaded"] == ex["generative_calls"] == 0
        and not out.get("result")
        and not out.get("evidence")
        and out["failure_trace"]["code"] == code,
        "Invalid refusal",
    )
    if code != "coverage_conflict":
        require(ex["steps_used"] == 0, "Forbidden work")


def command(req, private):
    cli = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        text=True,
        capture_output=True,
        check=True,
        timeout=20,
    )
    require(
        not any(k in cli.stdout or k in cli.stderr for k in private), "CLI disclosure"
    )
    return json.loads(cli.stdout)


def peak(client):
    status = Path(f"/proc/{client.process.pid}/status").read_text().splitlines()
    return int(next(line for line in status if line.startswith("VmHWM:")).split()[1])


async def evaluate(files, root, logs):
    pin = receipt(files)
    require(pin == json.loads(PLAN.read_text()), "Plan")
    network()
    work = BASE / "cases"
    work.mkdir()
    private = [MARK, str(root)]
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
        for idx, (sha, path) in enumerate(files):
            begin = time.monotonic()
            rows = entries(path)
            table = root / "contents.csv"
            table.write_text(
                "id,kind,bytes,private\n"
                + "".join(f"{i},{k},{v},{MARK}\n" for i, (k, v) in enumerate(rows))
            )
            token = grant(table, ttl=240)["file_ref"]
            private.append(token)
            try:
                common = {
                    "file_ref": token,
                    "inputs": {"table_summary": SPEC},
                    "policy": POLICY,
                }
                req = dict(common, capabilities=["stats"])
                plan = await main.tool("preview", request=req)
                require(
                    plan["status"] == "preview"
                    and not plan["execution"]["steps"]
                    and plan["planning"]["graph"][-1]["capability"]
                    == "integer_table_recount",
                    "Preview",
                )
                refusal(await peer.tool("analyze", request=req), "invalid_reference")
                times = {}
                for arm in ["analyze", *PROMPTS]:
                    tick = time.monotonic()
                    if arm == "analyze":
                        answer = await main.tool("analyze", request=req)
                    else:
                        answer = await main.tool(
                            "ask", instruction=PROMPTS[arm], **common
                        )
                    times[arm] = time.monotonic() - tick
                    result = check_response(answer, rows)
                    if arm == "analyze":
                        primary = result
                    else:
                        require(result == primary, "Automatic parity")
                require(
                    check_response(command(req, private), rows) == primary, "CLI parity"
                )
                for constraint, code in [
                    ({"exclude": ["stats"]}, "excluded"),
                    ({"max_steps": 1}, "verification_budget"),
                ]:
                    refusal(
                        await main.tool(
                            "analyze",
                            request={**req, "policy": {**POLICY, **constraint}},
                        ),
                        code,
                    )
                wrong = {
                    **req,
                    "inputs": {
                        "table_summary": dict(SPEC, expected_matches=len(rows) + 1)
                    },
                }
                refusal(await main.tool("analyze", request=wrong), "coverage_conflict")
            finally:
                revoke(token)
            refusal(await main.tool("analyze", request=req), "invalid_reference")
            total = time.monotonic() - begin
            mem = peak(main)
            require(
                total < pin["case_seconds"]
                and max(times.values()) < POLICY["max_seconds"]
                and 0 < mem <= 1024 * POLICY["max_mib"],
                "Budget",
            )
            record = {
                "sha": sha,
                "rows": len(rows),
                "times": times,
                "peak": mem,
                "elapsed": total,
            }
            (work / f"{idx}.json").write_text(json.dumps(record))
    logs.seek(0)
    raw = logs.read()
    require(raw and not any(k.encode() in raw for k in private), "Log disclosure")
    require(not any((root / "models").glob("**/*")) and pin == receipt(files), "Drift")
    network()
    records = [json.loads((work / f"{i}.json").read_text()) for i in range(len(files))]
    require(
        [r["sha"] for r in records] == [sha for sha, _ in files]
        and sum(r["rows"] for r in records) == pin["entries"],
        "Population",
    )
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
        files = wheels(Path(sys.argv[2]))
        data = (
            receipt(files)
            if sys.argv[1] == "plan"
            else asyncio.run(evaluate(files, Path(temp), logs))
        )
        print(json.dumps(data, indent=2, allow_nan=False))
