"""Audit selected-provider time estimates against installed MCP routes offline."""

import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import bitext
import route_matrix as routes
from check import HERE, digest, require
from delivery import tree
from horizon_trial import save
from isolation_probe import connect

import model_pool_mcp
from model_pool_mcp.qualification import seal

WORK = HERE.parent / "artifacts/benchmarks/v1/costplan"
PLAN = HERE / "cost-plan.json"
REFERENCE = HERE / "results/route-matrix.json"
WHEEL = WORK.parent / "rebuilt-costplan/model_pool_mcp-0.5.1-py3-none-any.whl"
CLAIMS = {
    "pt": (
        "O bilhete custa dez euros.",
        "bilhete",
        ["Preço do bilhete dez euros.", "O carro é branco."],
    ),
    "en": (
        "The ticket costs ten euros.",
        "ticket",
        ["Ticket price ten euros.", "The car is white."],
    ),
}


def pin():
    package = Path(model_pool_mcp.__file__).parent
    require(package.is_relative_to(Path(sys.prefix)), "Installed engine")
    return {
        "matrix": routes.plan(),
        "wheel": digest(WHEEL),
        "package": seal(tree(package)),
        "reference": digest(REFERENCE),
        "files": {
            f: digest(HERE / f)
            for f in (
                "cost_plan.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "delivery.py",
            )
        },
        "claims": seal(CLAIMS),
        "scope": "Operational regression only. Reuse the two Tatoeba control queries and all 12 conditions through MCP. Compare answers, costs in steps, skips and model identity against the previous recorded analysis. No new quality data.",
        "timing": "Measure analyze wall time separately from preview. Check E5 EN 1990.5 ms, omit missing profiles. Check mandatory rerank plus NLI in PT and EN for 3s and 4s in preview only, then observe each once with 60s. No prediction calibration.",
    }


async def preview(client, req):
    out = await client.tool("preview", request=req)
    require(
        not any(
            out["execution"][k]
            for k in ("steps_used", "models_loaded", "generative_calls")
        ),
        "Preview ran work",
    )
    return out


async def replay(client, home, req, prior):
    pre = await preview(client, req)
    started = time.monotonic()
    out = await client.tool("analyze", request=req)
    ms = round((time.monotonic() - started) * 1000, 2)
    result = routes.observation(out, req, home)
    require(
        result == prior and ms <= req["policy"]["max_seconds"] * 1000, "Execution drift"
    )
    row = {
        "observed_ms": ms,
        "steps": result["steps"],
        "models": result["models"],
        "status": result["status"],
    }
    if not result["steps"]:
        require(pre["error"]["code"] == result["code"], "Refusal")
        return row
    plan = pre["planning"]
    review = plan["cost_review"]
    pred = review["with_encoders"]
    order = plan["retrieval_selection"]["encoder_order"]
    timed = [routes.A] if routes.A in order and req["language"] == "en" else []
    require(
        pred["steps"] == result["steps"]
        and order == result["models"]
        and not review["selected"]["participants"]
        and review["measured_model_ms"] is None
        and not pred["unavailable"]
        and not pred["deadline_risk"]
        and [p["provider"] for p in pred["participants"]] == timed
        and pred["missing_profile"]
        == ["retrieval:" + k for k in order if k not in timed]
        and pred["profiled_ms"] == (1990.5 if timed else None),
        "Price or routing",
    )
    return {
        **row,
        "profiled_ms": pred["profiled_ms"],
        "missing": len(pred["missing_profile"]),
    }


async def claims(client):
    rows = {}
    for lang, (claim, query, passages) in CLAIMS.items():
        total = {"en": 3645, "pt": 3760}[lang]
        req = {
            "language": lang,
            "capabilities": ["verify_claim"],
            "inputs": {"claim": claim, "query": query, "passages": passages},
        }
        for seconds in (3, 4, 60):
            req["policy"] = {**routes.LIMITS, "max_seconds": seconds}
            cost = (await preview(client, req))["planning"]["cost_review"]
            selected = cost["selected"]
            require(
                cost["measured_model_ms"] is None
                and cost["required_steps"] == 2
                and cost["conditional"] == ["review"]
                and selected["profiled_ms"] == total
                and selected["deadline_risk"] == (seconds == 3)
                and [p["provider"] for p in selected["participants"]]
                == ["mmarco-minilm", "nli-minilm"]
                and all(
                    p["status"] == "experimental" and p["ms"] < 3000
                    for p in selected["participants"]
                ),
                "Aggregate",
            )
        started = time.monotonic()
        out = await client.tool("analyze", request=req)
        ms = round((time.monotonic() - started) * 1000, 2)
        ex = out["execution"]
        require(
            out["status"] == "ok"
            and out["result"]
            and out["result_evidence"]
            and not ex["generative_calls"]
            and 2 <= ex["models_loaded"] == ex["steps_used"] <= 3
            and ms <= 60000,
            "Claim trace",
        )
        rows[lang] = {
            "profiled_ms": total,
            "observed_ms": ms,
            "loads": ex["models_loaded"],
            "warning_seconds": [3],
        }
    return rows


async def run(folder):
    spec = pin()
    require(spec == json.loads(PLAN.read_bytes()), "Drift")
    folder.mkdir(mode=0o700)
    events = folder / "events"
    settings = {
        "PYTHONPATH": str(HERE / "observation") + os.pathsep + os.environ["PYTHONPATH"],
        "MODEL_POOL_TEST_EVENTS": str(events),
    }
    private = [str(HERE.parent)]
    reference = {
        (r["mode"], r["direction"]): r["responses"][0]
        for r in json.loads(REFERENCE.read_bytes())["rows"]
    }
    tasks = routes.cases()
    rows = []
    for mode, variant in spec["matrix"]["variants"].items():
        with bitext.store(variant["installed"]) as home:
            os.environ["MODEL_POOL_MINILM_RESEARCH"] = str(int(variant["research"]))
            async with connect(settings, private) as client:
                for lang, (inputs, gold) in tasks.items():
                    if mode == "literal_control":
                        inputs = {**inputs, "passages": list(inputs["passages"])}
                        inputs["passages"][gold] = inputs["query"]
                    req = {
                        "inputs": inputs,
                        "policy": variant["policy"],
                        "language": lang,
                        "capabilities": ["rerank"],
                    }
                    row = await replay(client, home, req, reference[mode, lang])
                    rows.append({"mode": mode, "direction": lang, **row})
    async with connect(
        {**settings, "MODEL_POOL_HOME": str(bitext.ROOT / "store")}, private
    ) as client:
        extra = await claims(client)
    counts = Counter(events.read_text().splitlines())
    workers = sum(len(row["models"]) for row in rows) + sum(
        x["loads"] for x in extra.values()
    )
    require(
        len(rows) == len(reference) == 24
        and counts == {"started": 13 + workers, "server": 13, "worker": workers},
        "Events",
    )
    save(
        folder / "report.json",
        {"plan": digest(PLAN), "events": counts, "routes": rows, "claims": extra},
    )


if __name__ == "__main__":
    if sys.argv[1] == "pin":
        save(PLAN, pin())
    else:
        require(
            sys.argv[1] == "run" and Path(sys.argv[2]).name == sys.argv[2], "Run label"
        )
        asyncio.run(run(WORK / sys.argv[2]))
