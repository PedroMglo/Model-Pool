"""Regression only. Reconcile measured costs on a known strict refusal over MCP."""

import asyncio
import json
import os
import sys
from pathlib import Path

import massive
from check import HERE, digest, require
from claim_scope import CAP, PLAN, POLICY, cases, plan, read
from delivery import tree
from disconnected_trial import network
from isolation_probe import connect
from rebuild_wheel import payload
from retrieval_diagnostic import PINS

import model_pool_mcp
from model_pool_mcp.catalog import root
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

RANKER = "mmarco-minilm"
RANKER_CAP = "rerank"
VERSIONS = ("claimscope", "claimcost")


async def exercise(main):
    for lang, batch in cases().items():
        _, claim, evidence, target = batch[2]
        prompt = (
            ("Verify the claim" if lang == "en" else "Verifica a afirmação")
            + " «"
            + claim
            + "»"
        )
        passages = [batch[10][2], evidence]
        for mode in ("adaptive", "contrast"):
            inputs = {"query": claim, "passages": passages, "evidence_mode": mode}
            policy = dict(POLICY, max_steps=3)
            out = await main.tool(
                "ask",
                instruction=prompt,
                inputs=inputs,
                presentation="diagnostic",
                policy=policy,
            )
            ref = await main.tool(
                "analyze",
                request={
                    "language": lang,
                    "capabilities": [CAP],
                    "inputs": dict(inputs, claim=claim),
                    "policy": policy,
                },
            )
            code = (
                ("conflict" if mode == "adaptive" else "insufficient_evidence")
                if lang == "en"
                else None
            )
            steps = [RANKER_CAP, CAP] + ([CAP] if code == "conflict" else [])
            for reply in (out, ref):
                require(
                    reply["status"] == ("abstain" if code else "ok")
                    and reply.get("error", {}).get("code") == code,
                    "Decision",
                )
                x = reply["execution"]
                require(
                    not x["generative_calls"] and x["steps_used"] == len(steps),
                    "Budget",
                )
                if code:
                    require(not reply.get("result"), "Withheld")
                else:
                    result = reply["result"]
                    require(
                        result["relation"] == target
                        and result["evidence"] == evidence
                        and result["passage_index"] == 1
                        and result == out["result"],
                        "Delivery",
                    )
                if code == "conflict" and reply is ref:
                    require(
                        reply["failure_trace"]["charged_steps"] == steps
                        and reply["failure_trace"]["worker_attempts"] == 3
                        and all(t not in json.dumps(reply) for t in (claim, *passages))
                        and not any(
                            k in reply
                            for k in ("operations", "evidence", "result_evidence")
                        ),
                        "Strict refusal",
                    )
                else:
                    first, second, *_ = reply["evidence"]
                    require(
                        first["capability"] == RANKER_CAP
                        and second["capability"] == CAP
                        and first["id"] in second["depends_on"],
                        "Lineage",
                    )
            yield {
                "language": lang,
                "mode": mode,
                "code": code,
                "expected_steps": steps,
                "response": seal(out.get("result") or None),
                **{
                    name: {
                        k: r["execution"].get(k)
                        for k in ("steps", "models_loaded", "peak_tree_rss_kib")
                    }
                    for name, r in (("ask", out), ("analyze", ref))
                },
            }


def audit(row, version):
    for channel in ("ask", "analyze"):
        x = row[channel]
        if (
            version == VERSIONS[0]
            and row["code"] == "conflict"
            and channel == "analyze"
        ):
            require(
                x == {"steps": [], "models_loaded": None, "peak_tree_rss_kib": None},
                "Baseline",
            )
        else:
            require(
                x["steps"] == row["expected_steps"]
                and x["models_loaded"] == len(x["steps"])
                and 0 < x["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024,
                "Measured cost",
            )


async def run(version):
    require(version in VERSIONS and plan() == read(PLAN), "Plan")
    isolated = network()
    installed = Path(model_pool_mcp.__file__).parent
    receipt = read(HERE / "results" / f"offline-{version}.json")
    wheel = (
        massive.BASE.parent
        / f"rebuilt-{version}"
        / "model_pool_mcp-0.5.1-py3-none-any.whl"
    )
    require(digest(wheel) == receipt["installation"]["candidate"]["wheel"], "Wheel")
    package = {
        k.removeprefix("model_pool_mcp/"): v
        for k, v in payload(wheel).items()
        if k.startswith("model_pool_mcp/")
    }
    require(
        installed.is_relative_to(Path(sys.prefix)) and tree(installed) == package,
        "Package",
    )
    with massive.nli_store():
        (root() / "models" / RANKER).symlink_to(
            (massive.ROOT / "store/models" / RANKER).resolve(strict=True)
        )
        revisions = {RANKER: PINS[RANKER], massive.NLI: massive.PINS[massive.NLI]}
        for model, rev in revisions.items():
            receipt = verify_artifacts(model)
            require(receipt["status"] == "ok" and receipt["revision"] == rev, "Weights")
        async with connect(
            {}, [str(HERE.parent), os.environ["MODEL_POOL_HOME"]]
        ) as main:
            rows = [row async for row in exercise(main)]
    for row in rows:
        audit(row, version)
    require(network() == isolated and len(rows) == 4, "Isolation")
    return {
        "plan": digest(PLAN),
        "script": digest(Path(__file__)),
        "wheel": digest(wheel),
        "revisions": revisions,
        "isolation": isolated,
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run(sys.argv[1])), indent=2))
