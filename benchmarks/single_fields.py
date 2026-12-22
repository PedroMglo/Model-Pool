"""Ablate the other encoder at proposal time, retaining the same strict field verifier."""

import asyncio
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import record_probe_score as replay
from check import HERE, LOCK, digest, require

b, f, r = replay.b, replay.f, replay.r
ROOT = b.BASE / "single-fields"
PLAN = HERE / "single-fields-plan.json"
CONTROL = HERE / "results/record-check.json"
JOBS = 3
LIMIT = 64


def prior(i, view, arm):
    return b.read(b.WORK / f"{i}.json")["cases"][view][arm]


def proposals():
    return b.seal(
        [
            prior(i, v, k)
            for i in range(b.BLOCKS)
            for v in f.q.VIEWS
            for k in (*f.METHODS, "consensus")
        ]
    )


def freeze():
    pin = b.freeze()
    require(replay.score() == b.read(CONTROL), "Control")
    return {
        "protocol": LOCK,
        "engine": pin["engine"],
        "network": pin["isolation"],
        "control": digest(CONTROL),
        "proposals": proposals(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                Path(__file__).name,
                "single_fields_score.py",
                "option_fields.py",
                "record_probe.py",
                "record_probe_score.py",
                "belebele_score.py",
                "paired.py",
            )
        },
        "rule": r.RULE,
        "jobs": JOBS,
        "max_steps_per_view": LIMIT,
        "arms": {k: b.config(k) for k in f.METHODS},
        "design": "Known questions and controls. For each encoder use its own sealed proposals, then the same encoder to check all four fields with direct grouped MCP. Keep only links present in both stages. Same balanced chunking by ordered proposals as before. Rotate providers. No retries. Seal before joining labels.",
        "primary": "Compare consensus proposals then strict E5 against E5 at both stages. Also compare consensus then strict MiniLM against MiniLM twice and all four policies on each view. Limit 64 steps per policy per block and view including both stages. Cost 10 per wrong and one per omitted available source. Report recovered and lost correct pairs, changed errors, paired loss interval, coverage and loads. Require lower partial loss than both single pipelines, >=98% precision with decisions in every partial block, and zero disjoint links. No promotion. Different batches and candidate sets can change reciprocal competition. Times from separate runs.",
    }


async def run(part):
    pin = b.read(PLAN)
    groups, fields = f.inventory()
    with b.bitext.store(f.METHODS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["network"], "Engine"
        )
        async with b.server() as (client, protocol):
            for i in range(part, b.BLOCKS, JOBS):
                cases = {}
                start = time.monotonic()
                for vi, view in enumerate(f.q.VIEWS):
                    rows = {}
                    for arm in f.METHODS[:: 1 if (vi + i) % 2 == 0 else -1]:
                        chunks = f.chunks(prior(i, view, arm)["links"])
                        runs = []
                        for j, chunk in enumerate(chunks):
                            (_, left), (_, right) = f.inputs(
                                chunk, groups[i][view], fields
                            )
                            row = await r.request(
                                client, home, left, right, arm, r.RULE
                            )
                            runs.append(row)
                            print(
                                i,
                                view,
                                arm,
                                j,
                                round(row["seconds"], 2),
                                file=sys.stderr,
                                flush=True,
                            )
                        rows[arm] = runs
                    cases[view] = rows
                elapsed = time.monotonic() - start
                require(elapsed < f.LIMIT, "Deadline")
                f.save(
                    ROOT / str(i),
                    {"cases": cases, "elapsed": elapsed, "protocol": protocol},
                )
        require(b.fingerprint() == pin["engine"], "Drift")


def batch(part):
    asyncio.run(run(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "blocks": [digest(ROOT / str(i)) for i in range(b.BLOCKS)],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        f.save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        require(freeze() == b.read(PLAN), "Plan")
        ROOT.mkdir()
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        require(freeze() == b.read(PLAN), "Drift")
        f.save(ROOT / "seal", receipt())
    else:
        raise ValueError("Action")
