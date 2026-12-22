"""Replay both fixed shortlist rules directly on the installed MCP transport."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import minds_trial as trial
from check import HERE, LOCK, call, digest, require, server
from disconnected_trial import network
from entity_validation import cli
from horizon_trial import save
from squad_context import read

from model_pool_mcp import rank_fusion
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = trial.build.ROOT
PLAN = HERE / "minds-replay-plan.json"
SOURCE = HERE / "results/minds.json"
PROMPTS = ["Reordena as listas", "Rerank the lists"]
POLICY = {
    "max_steps": 1,
    "max_seconds": 60,
    "max_threads": 1,
    "max_mib": 2048,
    "exclude": ["embed"],
}


def plan():
    require(
        Path(rank_fusion.__file__).is_relative_to(Path(sys.prefix)), "Installed package"
    )
    require(not (Path(os.environ["MODEL_POOL_HOME"]) / "models").exists(), "Store")
    return {
        "protocol": LOCK,
        "network": network(),
        "engine": fingerprint(),
        "installation": digest(HERE / "results/offline-rankfusion.json"),
        "implementation": digest(Path(rank_fusion.__file__)),
        "adapter": digest(Path(__file__)),
        "source": digest(SOURCE),
        "inputs": digest(trial.FILE),
        "rules": digest(trial.PLAN),
        "prompts": PROMPTS,
        "policy": POLICY,
        "seconds": 900,
        "scope": "Transport parity only. Consumer-supplied ranks from existing judgments-free MInDS searches. For each query in each catalogue replay pair and reserve. MCP preview and analyze for every request. CLI and PT/EN diagnostic ask on the first row of each language, catalogue, method and fold. No automatic decision or new qualification.",
    }


def cases(data):
    for locale in trial.build.SIZES:
        for fold in range(5):
            for arm in trial.ARMS:
                pack = data["results"][locale][str(fold)][arm]
                size = pack["size"]
                for i, (query, row) in enumerate(sorted(pack["rows"].items())):
                    scope = seal([data["plan"], pack["index"], query])
                    for method, n in (("reserved", 3), ("pair", 2)):
                        lists = [
                            {"scope": scope, "positions": row["singles"][key]}
                            for key in trial.NAMES[:n]
                        ]
                        inputs = {
                            "retrieval_mode": "rank_fusion",
                            "rank_fusion": {
                                "lists": lists,
                                "size": size,
                                "reserve": n == 3,
                                "limit": 8,
                            },
                        }
                        req = {
                            "inputs": inputs,
                            "capabilities": ["rerank"],
                            "policy": POLICY,
                            "language": locale[:2],
                        }
                        yield locale, arm, method, req, row[method], i == 0


def audit(out, req, expected):
    execution = out["execution"]
    require(
        out["status"] == "ok"
        and execution["generative_calls"] == execution["models_loaded"] == 0
        and execution["steps_used"] == 1
        and execution["steps"] == ["rerank"],
        "Steps",
    )
    (op,) = out["operations"]
    (event,) = out["evidence"]
    provenance = event["provenance"]
    result = out["result"]
    spec = req["inputs"]["rank_fusion"]
    require(
        event["capability"] == op["capability"] == "rerank"
        and op["evidence_id"] == event["id"]
        and not event["depends_on"]
        and out["result_evidence"] == {"rerank": [event["id"]]}
        and provenance == op["provenance"]
        and provenance["scope"] == result["scope"] == spec["lists"][0]["scope"]
        and provenance["source"] == result["source"] == "consumer"
        and provenance["engine"] == "rank_fusion"
        and provenance["quota"] == result["quota"] == (2 if spec["reserve"] else 0)
        and [r["index"] for r in result["ranking"]] == expected
        and len(expected) == 8,
        "Parity",
    )
    for item in result["ranking"]:
        ranks = {
            f"list_{i:02d}": x["positions"].index(item["index"]) + 1
            for i, x in enumerate(spec["lists"])
            if item["index"] in x["positions"]
        }
        require(
            item["ranks"] == ranks
            and item["protected"] == (min(ranks.values()) <= result["quota"]),
            "Ranks",
        )
    return result


async def run():
    start = time.monotonic()
    require(plan() == read(PLAN), "Plan")
    data = trial.load()
    require(digest(trial.FILE) == read(SOURCE)["proposals"], "Proposals")
    groups = {}
    controls = 0
    rows = []
    async with server() as (session, version):
        description = (await call(session, "capabilities", {}))["contracts"]["rerank"]
        require("rank_fusion" in description["retrieval_mode"], "Discovery")
        for locale, arm, method, req, expected, edge in cases(data):
            t = time.monotonic()
            preview = await call(session, "preview", {"request": req})
            require(
                preview["status"] == "preview"
                and preview["planning"]["steps"] == ["rerank"]
                and preview["execution"]["steps_used"]
                == preview["execution"]["models_loaded"]
                == 0,
                "Preview",
            )
            out = await call(session, "analyze", {"request": req})
            elapsed = time.monotonic() - t
            result = audit(out, req, expected)
            rows.append(seal([req, result]))
            groups.setdefault(f"{locale}.{arm}.{method}", []).append(elapsed)
            if edge:
                for prompt in [*PROMPTS, None]:
                    reply = (
                        await call(
                            session,
                            "ask",
                            {
                                "instruction": prompt,
                                "inputs": req["inputs"],
                                "policy": POLICY,
                                "presentation": "diagnostic",
                            },
                        )
                        if prompt
                        else await asyncio.to_thread(cli, req)
                    )
                    require(audit(reply, req, expected) == result, "Endpoint")
                    controls += 1
            require(time.monotonic() - t <= 60, "Timeout")
    seconds = time.monotonic() - start
    require(
        plan() == read(PLAN)
        and seconds <= 900
        and len(rows) == 4668
        and controls == 120,
        "Totals",
    )
    return {
        "plan": digest(PLAN),
        "version": version,
        "seconds": seconds,
        "cases": len(rows),
        "sealed": seal(rows),
        "controls": controls,
        "models": 0,
        "generations": 0,
        "promotion": False,
        "groups": {
            k: {
                "n": len(v),
                "p50": sorted(v)[len(v) // 2],
                "p95": sorted(v)[int(len(v) * 0.95)],
                "max": max(v),
            }
            for k, v in groups.items()
        },
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    else:
        print(json.dumps(asyncio.run(run()), sort_keys=True, allow_nan=False, indent=2))
