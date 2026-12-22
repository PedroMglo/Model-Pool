"""Joint application of exact selection and a critical proof to an offline review queue."""

import asyncio
import json
import os
import sys
import time
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

import exact_controls as controls
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from olm_review import cli
from selection_stdio import LIMITS, PROMPTS, validate

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

PARENT = HERE.parent / "artifacts/benchmarks"
BUNDLE = PARENT / "verified-full-7fdVps"
HASH = "0903b3fc9387c78134dc00ca8b10f12c75c272369cb38b467ee2f5e6c0651975"
ROOT = PARENT / "v1/Q07/package-review"
PLAN = HERE / "package-review-plan.json"
CAP = controls.OPT
BLOCK = 65536
GROUPS = 8
SLOTS = 4
LIMIT = 180


def inventory():
    manifest = BUNDLE / "offline.txt"
    require(digest(manifest) == HASH, "Local lock")
    pins = {x.split("--hash=sha256:")[1] for x in manifest.read_text().splitlines()}
    rows = {}
    for path in sorted((BUNDLE / "bundle").glob("*.whl")):
        require(path.is_file() and not path.is_symlink(), "Archive")
        key = digest(path)
        require(key in pins and key not in rows, "Unknown or repeated package")
        with ZipFile(path) as archive:
            names = archive.namelist()
            require(names and len(set(names)) == len(names), "Duplicate")
            value = sum(not k.endswith("/") for k in names)
        rows[key] = [(path.stat().st_size + BLOCK - 1) // BLOCK, value]
    require(set(rows) == pins and len(rows) == 130, "Bundle")
    return rows


def cases(items):
    for i in range(GROUPS):
        keys = sorted(items)[i::GROUPS]
        weights, values = zip(*(items[k] for k in keys), strict=True)
        for pct in (15, 50):
            capacity = max(min(weights), sum(weights) * pct // 100)
            yield {
                "group": i,
                "percent": pct,
                "weights": list(weights),
                "values": list(values),
                "capacity": capacity,
            }


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


def freeze(items):
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "package-review", "Consumer")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "package_review_score.py",
                "check.py",
                "exact_controls.py",
                "selection_stdio.py",
                "olm_review.py",
                "disconnected_trial.py",
            )
        },
        "lock": HASH,
        "inventory": seal(items),
        "tasks": seal(list(cases(items))),
        "engine": fingerprint(),
        "network": network(),
        "policy": LIMITS,
        "slots": SLOTS,
        "count": len(items),
        "block_bytes": BLOCK,
        "case_seconds": LIMIT,
        "scope": "Private read-only wheel metadata from the local offline installation. Plan inspection of archive members. No unpacking, installation or deployment. Simulated review budgets. Separate from KPLIB.",
        "design": "Sort by locked digest, round-robin into eight disjoint queues. Each queue measured at 15% and 50% of total 64 KiB transfer blocks rounded down, at least the smallest package weight. Objective is file count covered under both byte and four-package limits. Also request capacity alone. Force critical via service policy; preview, analyze, PT and EN ask, CLI, one-step denial for both. Seal before exhaustive scoring. No retries.",
        "criterion": "Compare exact capped result to enumeration, ratio greedy and taking first four most valuable packages of the uncapped optimum. Validate uncapped result separately. Require all accepted decisions optimal, objective parity, evidence, no models or generation and verified refusal at one step. No promotion.",
    }


def project(out, data):
    value = validate(out, data)
    result = out["result"]
    selected = result["selected"]
    limit = data.get("selection_max_items")
    require(result.get("selection_max_items") == limit, "Executed item limit")
    require(len(selected) <= (limit or len(data["weights"])), "Slots")
    require(out["execution"]["peak_tree_rss_kib"] <= LIMITS["max_mib"] * 1024, "Memory")
    return {
        "indices": selected,
        "value": value,
        "peak": out["execution"]["peak_tree_rss_kib"],
    }


async def request(client, data):
    req = {"capabilities": [CAP], "inputs": data, "policy": LIMITS}
    plan = await call(client, "preview", {"request": req})
    require(
        plan["status"] == "preview"
        and plan["planning"].get("selection_max_items")
        == data.get("selection_max_items")
        and not plan["execution"]["steps"]
        and plan["planning"]["risk"] == "critical",
        "Admission",
    )
    tick = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    elapsed = time.monotonic() - tick
    primary = project(out, data)
    others = [
        await call(
            client,
            "ask",
            {
                "instruction": s,
                "presentation": "diagnostic",
                "inputs": data,
                "policy": LIMITS,
            },
        )
        for s in PROMPTS
    ]
    others.append(await asyncio.to_thread(cli, req))
    parity = [project(other, data)["value"] == primary["value"] for other in others]
    denied = await call(
        client, "analyze", {"request": {**req, "policy": {**LIMITS, "max_steps": 1}}}
    )
    controls.check(denied, CAP, data, None, "verification_budget")
    require(denied["failure_trace"]["worker_attempts"] == 0, "Late refusal")
    return {**primary, "seconds": elapsed, "parity": parity, "denials": 1}


async def run():
    items = inventory()
    pin = json.loads(PLAN.read_text())
    require(freeze(items) == pin, "Drift")
    ROOT.mkdir(mode=0o700)
    save(ROOT / "items", items)
    async with server() as (client, protocol):
        caps = await call(client, "capabilities", {})
        require(
            caps["admission"]["minimum_risk"] == "critical"
            and "selection_max_items" in caps["contracts"][CAP],
            "Contract",
        )
        for idx, case in enumerate(cases(items)):
            start = time.monotonic()
            data = {k: case[k] for k in ("weights", "values", "capacity")}
            outputs = {}
            for arm in ("capped", "base")[
                :: 1 if (idx + case["group"]) % 2 == 0 else -1
            ]:
                fields = (
                    {**data, "selection_max_items": SLOTS} if arm == "capped" else data
                )
                outputs[arm] = await request(client, fields)
            elapsed = time.monotonic() - start
            require(elapsed < LIMIT, "Deadline")
            save(
                ROOT / str(idx),
                {"arms": outputs, "elapsed": elapsed, "protocol": protocol},
            )
            print(idx, round(elapsed, 2), file=sys.stderr, flush=True)
    require(freeze(inventory()) == pin, "Drift")
    save(ROOT / "seal", receipt())


def receipt():
    return {
        "plan": digest(PLAN),
        "items": digest(ROOT / "items"),
        "cases": [digest(ROOT / str(i)) for i in range(2 * GROUPS)],
    }


def optimum(weights, values, capacity, limit):
    return max(
        sum(values[i] for i in group)
        for size in range(limit + 1)
        for group in combinations(range(len(weights)), size)
        if sum(weights[i] for i in group) <= capacity
    )


def greedy(weights, values, capacity, limit):
    selected = []
    for i in sorted(
        range(len(weights)), key=lambda i: values[i] / weights[i], reverse=True
    ):
        if weights[i] <= capacity and len(selected) < limit:
            selected.append(i)
            capacity -= weights[i]
    return sum(values[i] for i in selected)


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        save(PLAN, freeze(inventory()))
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        raise ValueError("Action")
