"""An external consumer plans offline packs from the public iso-codes JSON catalogs."""

import asyncio
import json
import os
import sys
import time
from itertools import product
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from audited_pairs import events
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from wheel_inventory import command, refusal

import model_pool_mcp
from examples import catalog_pack
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

WORK = HERE.parent / "artifacts/benchmarks/v1/equationcheck"
PLAN = HERE / "catalog-pack-plan.json"
VERSIONS = ("lineproof", "equationcheck")
ARMS = ("analyze", "pt", "en")
BUDGETS = (32, 64, 96, 128, 512, 896, 1024, 1440)
POLICY = {
    "risk": "standard",
    "max_steps": 2,
    "max_mib": 1024,
    "max_threads": 1,
    "max_seconds": 20,
}
STAGES = {
    "recover": "solve_linear",
    "choose": "optimize_selection",
    "admit": "check_constraints",
    "tight": "check_constraints",
}


def inventory():
    records = []
    for f in sorted((WORK / "inputs").glob("iso_*.json")):
        data = json.loads(f.read_bytes())
        key = f.stem.removeprefix("iso_")
        require(
            list(data) == [key] and isinstance(data[key], list) and data[key], "Catalog"
        )
        records.append([f.name, digest(f), f.stat().st_size, len(data[key])])
    require(len(records) == len(BUDGETS), "Population")
    return records


def specification(records, i):
    counts = [r[3] for r in records]
    sizes = [r[2] for r in records]
    j, k = sorted([i, (i + 1) % len(records)])
    a, b = sizes[j], sizes[k]
    sizes[j] = sizes[k] = None
    return (sizes, counts, a + b, a - b, BUDGETS[i]), [a, b]


def alternatives(records, limit):
    weights = [(r[2] + 1023) // 1024 for r in records]
    value = [r[3] for r in records]
    best = 0
    for bits in product([0, 1], repeat=len(value)):
        chosen = [i for i, b in enumerate(bits) if b]
        if sum(weights[i] for i in chosen) <= limit:
            best = max(best, sum(value[i] for i in chosen))
    remaining = limit
    greedy = 0
    for i in sorted(range(len(value)), key=lambda i: -value[i] / weights[i]):
        if remaining >= weights[i]:
            greedy += value[i]
            remaining -= weights[i]
    return best, greedy


def wheel(key):
    return WORK.parent / ("rebuilt-" + key) / "model_pool_mcp-0.5.1-py3-none-any.whl"


def pin():
    verify()
    return {
        "protocol": LOCK,
        "catalogs": inventory(),
        "wheels": {k: digest(wheel(k)) for k in VERSIONS},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "catalog_trial.py",
                "../examples/catalog_pack.py",
                "check.py",
                "audited_pairs.py",
                "wheel_inventory.py",
                "isolation_probe.py",
                "disconnected_trial.py",
                "observation/sitecustomize.py",
            )
        },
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
        "source": "iso-codes-4.20.1-3.fc44, LGPL-2.1-or-later, /usr/share/iso-codes/json/iso_*.json",
        "rules": "One origin, eight constructed pack sizes in KiB. Each hides a consecutive pair in filename order, wrapping to first, sorted by index. True lengths from files. Value is number of JSON entries per file. Independent 1 KiB blocks. Compare exact solver value to all 256 subsets and greedy density. Validate selected pack at budget and one block below use. No write or deployment.",
        "scope": "Evaluate automatic PT/EN and structured analyze with server-enforced critical risk. Two constraint outcomes per pack. All four steps require their own proposal and proof. Compare old solve only, diagnostic after observed parsing bug. Never continue from a wrong reconstruction. Different versions are not independent populations. No promotion.",
        "checks": "Preview all stages. Refuse excluded capabilities, one-step budgets, conflicting equations and unsupported products. CLI parity on first pack. Observe local server and workers, markers on stdout and stderr. No full syscall audit.",
        "budgets": list(BUDGETS),
        "policy": POLICY,
        "case_seconds": 240,
        "arms": list(ARMS),
        "stages": STAGES,
    }


async def scenario(client, records, i, key, private):
    inputs, expected = specification(records, i)
    start = time.monotonic()
    routes = {}
    for arm in ARMS[i % 3 :] + ARMS[: i % 3]:
        jobs = {}

        async def send(stage, cap, values, prompts, arm=arm, jobs=jobs):
            req = {"inputs": values, "capabilities": [cap], "policy": POLICY}
            if arm == "analyze" and key == VERSIONS[-1]:
                pre = await client.tool("preview", request=req)
                require(
                    pre["status"] == "preview"
                    and pre["planning"]["risk"] == "critical"
                    and pre["planning"]["graph"][0]["capability"] == cap
                    and not pre["execution"]["steps"],
                    "Preview",
                )
                for constraint, code in [
                    ({"exclude": [cap]}, "excluded"),
                    ({"max_steps": 1}, "verification_budget"),
                ]:
                    refusal(
                        await client.tool(
                            "analyze",
                            request=dict(req, policy={**POLICY, **constraint}),
                        ),
                        code,
                    )
            args = {
                "inputs": {} if stage == "recover" else values,
                "policy": POLICY,
                "presentation": "diagnostic",
            }
            if stage == "recover" and arm != "analyze" and key == VERSIONS[-1]:
                conflicting = dict(
                    values, values=[values["values"][0] + 1, values["values"][1]]
                )
                refusal(
                    await client.tool(
                        "ask",
                        instruction=prompts[arm],
                        **dict(args, inputs=conflicting),
                    ),
                    "conflict",
                )
                invalid = prompts[arm].split(":")[0] + ": x*y=6"
                refusal(
                    await client.tool("ask", instruction=invalid, **args), "equations"
                )
            t = time.monotonic()
            if arm == "analyze":
                out = await client.tool("analyze", request=req)
            else:
                out = await client.tool("ask", instruction=prompts[arm], **args)
            elapsed = time.monotonic() - t
            peak = out["execution"]["peak_tree_rss_kib"]
            require(
                0 < elapsed < POLICY["max_seconds"]
                and 0 < peak <= POLICY["max_mib"] * 1024,
                "Resource limits",
            )
            if stage == "recover" and arm != "analyze" and key == VERSIONS[-1]:
                require(
                    out["result"]["verification"].get("written_equations") is True,
                    "Unverified text",
                )
            if i == 0 and arm == "analyze" and key == VERSIONS[-1]:
                other = command(req, private)
                require(
                    other["result"] == out["result"]
                    and other["execution"]["critical_checks"]
                    == out["execution"]["critical_checks"],
                    "CLI parity",
                )
            jobs[stage] = {
                "seconds": elapsed,
                "peak": peak,
                "result": out["result"],
                "proof": seal(
                    [
                        out["execution"]["critical_checks"],
                        out["result_evidence"],
                        out["evidence"],
                    ]
                ),
            }
            if key == VERSIONS[0]:
                r = catalog_pack.checked(out, cap, "linear", "rational_substitution")
                jobs[stage]["correct"] = r["rational_values"] == list(
                    map(str, expected)
                )
                raise StopBaseline
            return out

        try:
            choice = await catalog_pack.pack(send, *inputs)
        except StopBaseline:
            require(
                key == VERSIONS[0] and list(jobs) == ["recover"], "Historical scope"
            )
            choice = None
        routes[arm] = {"jobs": jobs, "choice": choice}
    best, greedy = alternatives(records, inputs[-1])
    if key == VERSIONS[-1]:
        primary = routes["analyze"]["choice"]
        require(
            primary["recovered"] == expected
            and primary["entries"] == best
            and all(a["choice"] == primary for a in routes.values()),
            "External check",
        )
    elapsed = time.monotonic() - start
    require(elapsed < 240, "Case time")
    return {
        "budget": inputs[-1],
        "best": best,
        "greedy": greedy,
        "routes": routes,
        "elapsed": elapsed,
    }


class StopBaseline(Exception):
    """The historical control runs only the first stage."""


async def run(key):
    plan = pin()
    require(
        key in VERSIONS
        and json.loads(PLAN.read_bytes()) == plan
        and os.getenv("MODEL_POOL_CONSUMER") == "balance-review"
        and os.getenv("MODEL_POOL_MIN_RISK") == "critical",
        "Pin",
    )
    base = Path(model_pool_mcp.__file__).parent
    with ZipFile(wheel(key)) as package:
        members = [
            k
            for k in package.namelist()
            if k.startswith("model_pool_mcp/") and k.endswith((".py", ".json"))
        ]
        require(
            len(members) == 56
            and all(package.read(k) == (base.parent / k).read_bytes() for k in members),
            "Wheel",
        )
    initial = network()
    engine = fingerprint()
    work = WORK / key
    work.mkdir()
    log = work / "events"
    settings = {
        "PYTHONPATH": str(HERE / "observation"),
        "MODEL_POOL_TEST_EVENTS": str(log),
    }
    private = [
        str(HERE.parent),
        str(work),
        "private_balance_0c6b",
        *[r[0] for r in plan["catalogs"]],
    ]
    (work / private[2]).touch()
    rows = []
    launch = asyncio.create_subprocess_exec
    with (work / "logs").open("xb") as logs:

        async def logged(*args, **kwargs):
            return await launch(*args, stderr=logs, **kwargs)

        with (
            patch.object(asyncio, "create_subprocess_exec", logged),
            patch.dict(os.environ, settings),
        ):
            async with connect(settings, private) as client:
                for i in range(len(BUDGETS)):
                    rows.append(
                        await scenario(client, plan["catalogs"], i, key, private)
                    )
                    print(i, round(rows[-1]["elapsed"], 3), file=sys.stderr, flush=True)
            require(client.process.returncode == 0, "Server exit")
    raw = (work / "logs").read_bytes()
    require(raw and not any(k.encode() in raw for k in private), "Log markers")
    current = key == VERSIONS[-1]
    observed = events(log, 1, 4 if current else 0, 100 if current else 24)
    require(pin() == plan and fingerprint() == engine and network() == initial, "Drift")
    return {
        "engine": engine,
        "wheel": plan["wheels"][key],
        "plan": digest(PLAN),
        "events": observed,
        "isolation": initial,
        "stderr_bytes": len(raw),
        "preview": 32 if current else 0,
        "denials": 96 if current else 0,
        "cases": rows,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "plan":
        print(json.dumps(pin(), indent=2))
    else:
        print(json.dumps(asyncio.run(run(action)), indent=2))
