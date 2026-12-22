"""Replay missing encoder costs without modifying the sealed reading experiment."""

import asyncio
import json
import sys
import time
from pathlib import Path

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from mmlong_rank import research
from squad_context import PLAN, POLICY, ROOT, extract, read, sample
from squad_context_score import score

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

ORIGINAL = HERE / "results/squad-context.json"


async def replay(client, directory, query, lines):
    path = directory.parent / "reading.txt"
    path.write_text("\n".join(lines), encoding="utf-8")
    token = grant(path, ttl=180)["file_ref"]
    try:
        req = {
            "file_ref": token,
            "capabilities": ["rerank"],
            "language": "en",
            "inputs": {
                "query": query,
                "context_size": 3,
                "retrieval_mode": "cooperative",
                "retrieval_overflow": "reject",
            },
            "policy": POLICY,
        }
        args = {"request": req}
        preview = await call(client, "preview", args)
        require(
            preview["status"] == "preview"
            and preview["execution"]["models_loaded"] == 0,
            "Preview",
        )
        start = time.monotonic()
        out = await call(client, "analyze", args)
        elapsed = time.monotonic() - start
    finally:
        revoke(token)
    return out, elapsed


def audit(old, out, lines, elapsed, pins):
    ex = out["execution"]
    rejected = ex.get("rejected_encoders", [])
    missing = old["loads"] is None
    require(
        len(rejected) == int(missing)
        and ex["models_loaded"] == (2 if missing else old["loads"])
        and ex["steps_used"] == old["steps"]
        and 0 < ex["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024
        and elapsed <= POLICY["max_seconds"],
        "Cost",
    )
    if missing:
        op = rejected[0]
        require(
            op["capability"] == "embed"
            and op["model"] == "paraphrase-minilm"
            and op["error"] == "token_limit"
            and op["revision"] == pins[op["model"]]
            and 0 < op["peak_tree_rss_kib"] <= ex["peak_tree_rss_kib"]
            and 0 < op["elapsed_ms"] <= elapsed * 1000 + 1
            and set(op)
            == {
                "capability",
                "model",
                "revision",
                "error",
                "elapsed_ms",
                "peak_tree_rss_kib",
            },
            "Rejection",
        )
    # The sealed extractor compares delivered evidence to *contributing* loads.
    # Supply this projection on a copy. Check both raw totals and evidence.
    view = {
        **out,
        "execution": {**ex, "models_loaded": ex["models_loaded"] - len(rejected)},
    }
    current = extract(view, lines)
    for k in (
        "status",
        "error",
        "models",
        "rank",
        "context",
        "skipped",
        "split_passages",
        "candidates",
    ):
        require(current.get(k) == old.get(k), "Changed " + k)
    if current["status"] == "ok":
        require(current["models"] == ["e5-small"], "Incorrect evidence")
    else:
        require(
            current["error"] == "ambiguous_context"
            and not out.get("evidence")
            and not out.get("result_evidence")
            and out["failure_trace"]["worker_attempts"] == 2,
            "Failure trace",
        )
    return {
        "status": current["status"],
        "unknown_before": missing,
        "loads": ex["models_loaded"],
        "steps": ex["steps_used"],
        "rejected": rejected,
        "peak": ex["peak_tree_rss_kib"],
        "seconds": elapsed,
    }


async def run():
    verify()
    plan = read(PLAN)
    require(network() == plan["isolation"] and read(ORIGINAL) == score(), "Source")
    rows = sample()
    historical = [read(ROOT / f"{k}.json")["arms"]["reject"] for k in rows]
    controls = [i for i, row in enumerate(historical) if row["loads"] is not None][:2]
    selected = [
        i for i, row in enumerate(historical) if row["loads"] is None or i in controls
    ]
    require(len(selected) == 16, "Coverage")
    with research() as directory:
        for name, revision in plan["pins"].items():
            status = verify_artifacts(name)
            require(status["status"] == "ok" and status["revision"] == revision, "Pins")
        engine = fingerprint()
        results = []
        async with server() as (client, protocol):
            for i, (query, lines) in enumerate(rows.values()):
                if i not in selected:
                    continue
                out, elapsed = await replay(client, directory, query, lines)
                report = audit(historical[i], out, lines, elapsed, plan["pins"])
                results.append({"case": i, **report})
                print("case", i, report["status"], file=sys.stderr)
        require(engine == fingerprint(), "Engine drift")
    return {
        "protocol": LOCK,
        "stdio": protocol,
        "engine": engine,
        "adapter": digest(Path(__file__)),
        "plan": digest(PLAN),
        "source": digest(ORIGINAL),
        "isolation": network(),
        "cases": results,
        "scope": "Diagnostic replay. All unknown load counts of the reject arm plus its first two metered controls. Compare status, error, steps, ranking, context, contributing models, skips and splits against the original sealed records. No new quality measurement or replacement of historical costs.",
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
