"""Two independent stdio consumers on the same operator store, no resident pool."""

import argparse
import asyncio
import json
import math
import time
from collections import Counter
from pathlib import Path

from benchmarks.campaign_report import timing
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import SHA, TABLE, groups
from benchmarks.resource_probe import measured

POLICY = {"max_threads": 2, "max_seconds": 60, "max_mib": 4096, "max_vram_mib": 0}
REVIEW = {
    "query": "What colour are the station doors?",
    "rankings": [
        {
            "id": "caller",
            "channel": "provided",
            "hits": [
                {
                    "candidate": {
                        "id": str(i),
                        "text": text,
                        "derivation": "native_text",
                        "source": {"source_id": str(i), "modality": "text"},
                    }
                }
                for i, text in enumerate(
                    (
                        "The clock is at the station.",
                        "The station doors are blue.",
                        "The train is red.",
                        "Station staff open at eight.",
                    )
                )
            ],
        }
    ],
    "policy": POLICY,
    "rerank": True,
    "limit": 2,
    "claims": [{"id": "door", "text": "The station doors are blue."}],
}


def select(path):
    bundle = json.loads(path.read_text())
    if bundle["sha256"] != SHA:
        raise ValueError("Expected public bilingual passages")
    by_language = {
        lang: [
            r
            for r in bundle["entries"][TABLE]
            if r["candidate"]["metadata"] == {"language": lang, "strategy": "recursive"}
        ][:32]
        for lang in ("pt", "en")
    }
    rows = [r for pair in zip(*by_language.values(), strict=True) for r in pair]
    if len(rows) != 64:
        raise ValueError("Expected 32 passages per language")
    return rows


def verify_vectors(output, expected):
    rows = output["items"]
    maximum = 0
    exact = 0
    for new, old in zip(rows, expected, strict=True):
        if (
            new["candidate"] != old["candidate"]
            or output["representation"] != old["candidate"]["representation"]
        ):
            raise ValueError("Representation or source changed across execution modes")
        maximum = max(
            maximum,
            max(abs(a - b) for a, b in zip(new["vector"], old["vector"], strict=True)),
        )
        exact += int(new["vector"] == old["vector"])
    if not math.isfinite(maximum) or maximum > 1e-5:
        raise ValueError("Embedding differs from batch reference")
    return {
        "max_coordinate_delta": maximum,
        "exact_vectors": exact,
        "loads": output["execution"]["models_loaded"],
        "worker_tree_peak_kib": output["execution"]["peak_tree_rss_kib"],
    }


async def request(session, rows=None):
    if rows is None:
        tool = "knowledge_v1"
        body = REVIEW
    else:
        tool = "embed_chunks_v1"
        body = {
            "chunks": [r["candidate"] for r in rows],
            "policy": POLICY,
            "expected_representation": rows[0]["candidate"]["representation"],
        }
    start = time.perf_counter()
    reply = await session.call_tool(tool, {"request": body})
    elapsed = (time.perf_counter() - start) * 1000
    result = reply.structuredContent
    if reply.isError or not result:
        raise ValueError("No structured MCP reply")
    receipt = {"tool": tool, "ms": elapsed}
    if result["status"] != "ok":
        failures = [
            *result.get("errors", []),
            *(
                item
                for item in result.get("stages", {}).values()
                if item["status"] == "unavailable"
            ),
        ]
        if not failures or any(item["code"] != "busy" for item in failures):
            raise ValueError("Unexpected specialist failure")
        if rows is None and not result["abstained"]:
            raise ValueError("Missing abstention when a requested check failed")
        return {**receipt, "status": "busy"}
    if rows:
        return {**receipt, "status": "ok", **verify_vectors(result, rows)}
    if any(result["stages"][key]["status"] != "ok" for key in ("rerank", "nli")):
        raise ValueError("Review did not use both workers")
    return {
        **receipt,
        "status": "ok",
        "ids": [r["candidate"]["id"] for r in result["hits"]],
        "verdict": result["claims"][0]["status"],
        "worker_tree_peak_kib": max(
            result["stages"][key]["peak_tree_rss_kib"] for key in ("rerank", "nli")
        ),
    }


def stats(records):
    ok = [r for r in records if r["status"] == "ok"]
    busy = [r for r in records if r["status"] == "busy"]
    summary = {"counts": dict(Counter(r["status"] for r in records))}
    if busy:
        summary["busy"] = timing([r["ms"] for r in busy])
    if ok:
        summary["completed"] = timing([r["ms"] for r in ok])
        summary["worker_tree_peak_kib"] = max(r["worker_tree_peak_kib"] for r in ok)
        if "loads" in ok[0]:
            summary.update(
                loads=sum(r["loads"] for r in ok),
                max_coordinate_delta=max(r["max_coordinate_delta"] for r in ok),
                exact_vectors=sum(r["exact_vectors"] for r in ok),
            )
        else:
            outcomes = {(tuple(r["ids"]), r["verdict"]) for r in ok}
            if len(outcomes) != 1:
                raise ValueError("Unstable shortlist or claim verdict")
            summary["reference"] = outcomes.pop()
    return summary


async def batches(rows, device):
    results = {}
    async with registered_mcp_session(queue_ms=0) as client:
        for width in (1, 4, 16, 64):
            with measured(device=device) as resources:
                samples = [
                    await request(client, group) for group in groups(rows, width)
                ]
            if any(r["status"] != "ok" for r in samples):
                raise ValueError("Could not compare identical embedding workloads")
            results[width] = {
                **stats(samples),
                "resources": resources,
                "passages_per_s": round(64000 / sum(r["ms"] for r in samples), 3),
            }
    return results


async def exercise(rows, rounds, queue, parallel, device):
    samples = []
    async with (
        registered_mcp_session(queue_ms=queue) as encoder,
        registered_mcp_session(queue_ms=queue) as review,
    ):
        for client in (encoder, review):
            caps = (await client.call_tool("capabilities", {})).structuredContent
            if caps["admission"]["queue_ms"] != queue or caps["admission"]["wait_ms"]:
                raise ValueError("Different admission policy")
        with measured(device=device) as resources:
            start = time.perf_counter()
            for index in range(rounds):
                pair = [request(encoder, rows[:16]), request(review)]
                if index % 2:
                    pair.reverse()
                if parallel:
                    samples.extend(await asyncio.gather(*pair))
                else:
                    samples.extend([await job for job in pair])
            elapsed = time.perf_counter() - start
    completed = sum(r["status"] == "ok" for r in samples)
    return {
        "rounds": rounds,
        "queue_ms": queue,
        "parallel": parallel,
        "resources": resources,
        "success_fraction": completed / len(samples),
        "completed_per_s": round(completed / elapsed, 3),
        "tools": {
            tool: stats([r for r in samples if r["tool"] == tool])
            for tool in ("knowledge_v1", "embed_chunks_v1")
        },
    }


async def evaluate(rows, rounds, device):
    report = {
        "schema_version": 1,
        "policy": POLICY,
        "source_sha256": SHA,
        "passages": len(rows),
        "batch": await batches(rows, device),
    }
    print("Batch comparison complete", flush=True)
    for name, queue, parallel in (
        ("serial", 0, False),
        ("immediate", 0, True),
        ("ordered", 10000, True),
    ):
        case = report[name] = await exercise(rows, rounds, queue, parallel, device)
        observed = case["tools"]["knowledge_v1"].get("reference")
        if (
            observed
            and observed != report["serial"]["tools"]["knowledge_v1"]["reference"]
        ):
            raise ValueError("Concurrent review disagrees with serial execution")
        print(name, case["success_fraction"], flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pira", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rounds", type=int, choices=range(2, 31), default=12)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    report = asyncio.run(evaluate(select(args.pira), args.rounds, args.measure_device))
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
