"""Reverse the queue crossover on open MInDS catalogues with a different encoder."""

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import fusion_contention as base
import minds_replay
import minds_trial
import mixed_queue
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read

from model_pool_mcp.qualification import seal

MODEL = "paraphrase-minilm"
REVISION = read(minds_trial.build.PLAN)["models"][MODEL]
PLAN = HERE / "fusion-transfer-plan.json"
ORDER = [True, False, False, True]
original_check = mixed_queue.check_output


def load(index, heavy):
    require(index == 0 and heavy, "Unexpected encoder job")
    req = mixed_queue.task(index)
    req["inputs"]["texts"] = [
        f"{base.MARKERS[index]} {j} " + "the blue boat sailed across the sea " * 8
        for j in range(mixed_queue.BATCH)
    ]
    req["policy"]["exclude_models"] = ["e5-small"]
    return req


def check_output(out, count):
    (op,) = out["operations"]
    p = op["provenance"]
    require(p["model"] == MODEL and p["revision"] == REVISION, "Research model")
    return original_check(out, count)


def requests():
    require(
        digest(minds_trial.FILE) == read(minds_replay.SOURCE)["proposals"],
        "Sealed inputs",
    )
    rows = [
        (req, expected)
        for _, arm, _, req, expected, _ in minds_replay.cases(minds_trial.load())
        if arm == "open"
    ]
    require(
        len(rows) == 2334
        and sum(req["inputs"]["rank_fusion"]["reserve"] for req, _ in rows) == 1167,
        "Catalogue size",
    )
    return sorted(rows, key=lambda r: seal(r[0]))


def plan(rows):
    pin = base.plan(rows)
    return {
        **pin,
        "prior": digest(HERE / "results/fusion-contention.json"),
        "reference": digest(minds_replay.SOURCE),
        "adapter": digest(Path(__file__)),
        "trial": digest(HERE / "minds_trial.py"),
        "model": REVISION,
        "order": ORDER,
        "load": seal(load(0, True)),
        "authorization": "Research store only. MiniLM replaces E5 in the isolated background process. Default store unchanged.",
        "design": "Open MInDS PT and EN, all five folds, pair and reserved lists. 2334 requests per run from 1167 transcripts. Same admission policies and timing boundaries as the HINT3 experiment. Eight MiniLM loads per run plus one warmup, shorter synthetic strings to stay within the token limit. Reverse order. Different load and content, compare within each pair only.",
        "criterion": pin["criterion"].replace("E5", "MiniLM"),
    }


async def run(rows):
    require(plan(rows) == read(PLAN), "Plan")
    model = HERE.parent / "artifacts/benchmarks/research-store/models" / MODEL
    with (
        patch.dict(os.environ, MODEL_POOL_MINILM_RESEARCH="1"),
        patch.object(base, "PLAN", PLAN),
        patch.object(base.hint_vectors, "MODEL", MODEL),
        patch.multiple(mixed_queue, request=load, check_output=check_output),
    ):
        rounds = [
            await base.round_trip(v, rows, model.resolve(strict=True)) for v in ORDER
        ]
    require(
        plan(requests()) == read(PLAN) and len({r["load"] for r in rounds}) == 1,
        "Drift",
    )
    pairs = [
        {
            "seconds_saved": rounds[a]["seconds"] - rounds[b]["seconds"],
            "first_p95_saved": rounds[a]["first"]["p95"] - rounds[b]["first"]["p95"],
            "minilm_p95_change": rounds[b]["embedding"]["p95"]
            - rounds[a]["embedding"]["p95"],
        }
        for a, b in ((1, 0), (2, 3))
    ]
    return {
        "plan": digest(PLAN),
        "pairs": pairs,
        "runs": rounds,
        "signal": all(
            p["seconds_saved"] > 0 and p["first_p95_saved"] > 0 for p in pairs
        ),
        "promotion": False,
        "scope": "Operational crossover diagnostic on the same host. Two proposals per request, two languages from one dataset. No accuracy or generalized throughput claim.",
    }


if __name__ == "__main__":
    rows = requests()
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan(rows))
    elif sys.argv[1:] == ["run"]:
        print(
            json.dumps(
                asyncio.run(run(rows)), sort_keys=True, allow_nan=False, indent=2
            )
        )
    else:
        raise SystemExit("Expected pin or run")
