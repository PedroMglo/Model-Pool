"""Verify the development transport on mixed and all-empty batches, offline."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import entity_validation as trial
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

PLAN = HERE / "entity-coverage-plan.json"
EMPTY = ["It is quiet here.", "Está tudo calmo."]
CASES = {
    "mixed": [
        ["My name is Alice Smith.", EMPTY[1]],
        ["O meu nome é João Silva.", EMPTY[0]],
    ],
    "empty": [[EMPTY[0]], [EMPTY[1]]],
}


def plan():
    verify()
    for model, revision in trial.original.PINS.items():
        manifest = verify_artifacts(model)
        require(
            manifest["status"] == "ok" and manifest["revision"] == revision, "Weights"
        )
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "isolation": network(),
        "files": {
            k: digest(HERE / k)
            for k in (
                "entity_coverage.py",
                "entity_validation.py",
                "crossner_review.py",
                "check.py",
                "disconnected_trial.py",
                "horizon_trial.py",
            )
        },
        "models": trial.original.PINS,
        "batches": CASES,
        "prompts": trial.original.PROMPTS,
        "case_seconds": 1200,
        "policy": {**trial.POLICY, "max_steps": 2},
        "labels": ["person"],
        "scope": "Local diagnostic only. Compare exact spans and status without disclosing texts. Two steps and one load per executed request. No quality credit.",
    }


def check(out, groups, private):
    hits = trial.checked(out, len(groups), private + EMPTY)
    if not hits:
        require(
            not out.get("evidence") and not out.get("result_evidence"), "Empty evidence"
        )
        return []
    result = out["result"]
    sources = [s for g in groups for s in g]
    sizes = list(map(len, groups))
    require(
        result["text_count"] == len(sources)
        and result["batch_sizes"] == sizes
        and result["without_hits"]
        == sorted(set(range(len(sources))) - {i for i, *_ in hits}),
        "Coverage",
    )
    require(
        all(
            sources[x["text_index"]][x["start"] : x["end"]] == x["text"]
            for x in result["entities"]
        ),
        "Offset",
    )
    (e,) = out["evidence"]
    loc = e["location"]
    require(
        e["id"] in out["result_evidence"]["entities"]
        and loc["texts"] == len(sources)
        and loc["batch_sizes"] == sizes
        and sorted(loc["spans"]) == [list(h[:3]) for h in hits],
        "Evidence",
    )
    return hits


async def run():
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Drift")
    results = {}
    async with server() as (session, _):
        require(
            "batch"
            in (await call(session, "capabilities", {}))["contracts"][trial.CAP],
            "Discovery",
        )
        for name, groups in CASES.items():
            t = time.monotonic()
            args = {
                "inputs": {"entity_batches": groups, "labels": pin["labels"]},
                "policy": pin["policy"],
            }
            req = {"capabilities": [trial.CAP], **args}
            preview = await call(session, "preview", {"request": req})
            require(
                preview["status"] == "preview"
                and preview["planning"]["entity_batch_sizes"] == list(map(len, groups))
                and not preview["execution"]["models_loaded"]
                and not preview["execution"]["steps"],
                "Preview",
            )
            replies = [await call(session, "analyze", {"request": req})]
            for prompt in pin["prompts"]:
                replies.append(
                    await call(
                        session,
                        "ask",
                        {"instruction": prompt, "presentation": "diagnostic", **args},
                    )
                )
            replies.append(await asyncio.to_thread(trial.cli, req))
            parsed = [
                check(r, groups, [str(root()), str(HERE.parent)]) for r in replies
            ]
            elapsed = time.monotonic() - t
            require(
                all(items == parsed[0] for items in parsed)
                and elapsed <= pin["case_seconds"],
                "Parity",
            )
            results[name] = {
                "answers": len(replies),
                "status": replies[0]["status"],
                "matched": sorted({h[0] for h in parsed[0]}),
                "spans": seal(parsed[0]),
                "seconds": elapsed,
                "peak_kib": max(r["execution"]["peak_tree_rss_kib"] for r in replies),
            }
    require(pin == plan(), "Final drift")
    return {"plan": digest(PLAN), "results": results}


if __name__ == "__main__":
    store = root()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        (Path(home) / "models").symlink_to((store / "models").resolve())
        if sys.argv[1:] == ["pin"]:
            save(PLAN, plan())
        else:
            require(sys.argv[1:] == ["run"], "pin | run")
            print(json.dumps(asyncio.run(run()), indent=2, sort_keys=True))
