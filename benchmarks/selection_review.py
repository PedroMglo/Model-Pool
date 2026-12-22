"""KPLIB Q07. Full solver replay and per-stratum MCP critical checks."""

import asyncio
import hashlib
import json
import os
import statistics
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify

from model_pool_mcp.contracts import Inputs
from model_pool_mcp.extended import builtins
from model_pool_mcp.graph import independently_verify
from model_pool_mcp.policy import fingerprint

ROOT = HERE.parent / "artifacts/benchmarks/v1/Q07"
REV = "c5bea0df8169749caaba5ce7dfcf21437aa1ca5c"


def inventory():
    tree = json.loads((ROOT / "tree.json").read_text())
    require(not tree["truncated"] and tree["sha"] == REV, "Git revision")
    groups = {}
    excluded = {"count": 0, "numeric": 0}
    hashes = {}
    for entry in tree["tree"]:
        path = entry["path"]
        if not path.endswith(".kp"):
            continue
        if int(path.split("/")[1][1:]) > 100:
            excluded["count"] += 1
            continue
        b = (ROOT / "kplib" / path).read_bytes()
        require(
            hashlib.sha1(f"blob {len(b)}\0".encode() + b).hexdigest() == entry["sha"],
            path,
        )
        hashes[path] = hashlib.sha256(b).hexdigest()
        n, c, *pairs = map(int, b.split())
        require(len(pairs) == 2 * n and n <= 100, path)
        if max(c, *pairs) > 1_000_000 or min(c, *pairs) < 0:
            excluded["numeric"] += 1
            continue
        groups.setdefault(path.rsplit("/", 1)[0], []).append((path, c, pairs))
    require(len(hashes) == 5200 and sum(map(len, groups.values())) == 4800, "Q07 count")
    return (
        groups,
        excluded,
        hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest(),
    )


def greedy(c, profits, weights):
    result = 0
    for i in sorted(
        range(len(weights)),
        key=lambda i: profits[i] / weights[i] if weights[i] else float("inf"),
        reverse=True,
    ):
        if weights[i] <= c:
            result += profits[i]
            c -= weights[i]
    return result


async def replay(batch):
    results = {}
    async with server() as (session, _):
        for name, group in batch:
            logs = []
            for path, capacity, items in sorted(group):
                inputs = Inputs(
                    values=items[::2], weights=items[1::2], capacity=capacity
                )
                start = time.monotonic()
                result = builtins("optimize_selection", inputs.model_dump())
                record = {
                    "status": result["status"],
                    "legacy_budget_exceeded": (capacity + 1) * len(inputs.weights)
                    > 1_000_000,
                }
                if result["status"] == "OPTIMAL":
                    independently_verify("optimize", result, inputs)
                    record["gap"] = result["total_value"] - greedy(
                        capacity, inputs.values, inputs.weights
                    )
                    require(record["gap"] >= 0, path)
                record["ms"] = (time.monotonic() - start) * 1000
                if not logs:
                    r = await call(
                        session,
                        "analyze",
                        {
                            "request": {
                                "schema_version": 1,
                                "capabilities": ["optimize_selection"],
                                "inputs": inputs.model_dump(exclude_defaults=True),
                                "policy": {
                                    "risk": "critical",
                                    "max_steps": 2,
                                    "max_seconds": 30,
                                    "max_mib": 2048,
                                    "max_threads": 1,
                                },
                            }
                        },
                    )
                    record["stdio"] = {
                        "id": path,
                        "status": r["status"],
                        "execution": r["execution"],
                    }
                    if r["status"] == "ok":
                        require(
                            r["result"]["verification"]["verified"]
                            and r["result"]["total_value"] == result["total_value"]
                            and r["execution"]["models_loaded"]
                            == r["execution"]["generative_calls"]
                            == 0,
                            path,
                        )
                    else:
                        record["stdio"]["reason"] = r["error"]["code"]
                logs.append(record)
            results[name] = logs
            print(name, len(logs), file=sys.stderr, flush=True)
    return results


def worker(batch):
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        return asyncio.run(replay(batch))


def summarize(rows):
    gaps = [r["gap"] for r in rows if "gap" in r]
    times = [r["ms"] for r in rows]
    return {
        "cases": len(rows),
        "verified": len(gaps),
        "greedy_exact": gaps.count(0),
        "mean_greedy_gap": statistics.mean(gaps) if gaps else None,
        "above_old_ceiling": sum(r["legacy_budget_exceeded"] for r in rows),
        "component_p50_ms": statistics.median(times),
        "component_p95_ms": statistics.quantiles(times, n=100, method="inclusive")[94],
    }


def main():
    verify()
    groups, excluded, seal = inventory()
    receipt = {
        "engine": fingerprint(),
        "evaluator": digest(Path(__file__)),
        "lock": LOCK,
        "git_revision": REV,
        "source": "https://github.com/likr/kplib",
        "license": "CC BY 4.0",
        "inventory": seal,
    }
    jobs = 5
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        batches = pool.map(worker, [list(groups.items())[i::jobs] for i in range(jobs)])
        rows = {k: v for batch in batches for k, v in batch.items()}
    report = {
        "receipt": receipt,
        "excluded": excluded,
        "summary": summarize([r for logs in rows.values() for r in logs]),
        "groups": {
            k: {**summarize(v), "stdio": v[0]["stdio"]} for k, v in rows.items()
        },
    }
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
