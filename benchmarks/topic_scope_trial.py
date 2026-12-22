"""Paired label wording, exclusions and selective verification via installed MCP."""

import asyncio
import fcntl
import json
import sys
import time

import topic_trial as t
from check import HERE, LOCK, call, digest, require, server
from topic_scope_data import TOPICS, catalog, inventory

from examples.scope_review import decide, measure, review
from model_pool_mcp.qualification import seal

ROOT = t.ROOT / "scope-review"
PLAN = HERE / "topic-scope-plan.json"
POLICY = t.POLICY | {"max_steps": 34}
SIZE = 16


def freeze(data, sources):
    baseline = HERE / "results/topic-repeat.json"
    old = json.loads(baseline.read_bytes())
    require(
        all(digest(t.WORK / "repeat" / k) == v for k, v in old["blocks"].items()),
        "Repeat blocks",
    )
    return {
        "protocol": LOCK,
        "prior": digest(baseline),
        "wheel": digest(t.WHEEL),
        "engine": t.m.fingerprint(),
        "files": {
            f: digest(HERE / f)
            for f in (
                "topic_scope_trial.py",
                "topic_scope_data.py",
                "../examples/scope_review.py",
                "minds_audio.py",
                "minds_read.py",
                "topic-repeat-plan.json",
                "topic_repeat.py",
                "topic-review-plan.json",
                "topic_trial.py",
                "topic_repeat_score.py",
            )
        },
        "samples": {panel: seal(rows) for panel, rows in data.items()},
        "minds": sources,
        "topics": TOPICS,
        "policy": POLICY,
        "design": "Each language and catalogue has 64 supported, 32 named excluded and 32 unnamed unsupported cases. Reuse 96 cases per MASSIVE panel as diagnosis, adding two scenarios. MInDS transcripts are from an earlier study but new to this procedure. Names vs descriptions crossed with two named exclusions vs none. Retain the E5 top allowed candidate only for gap >= .01 against other allowed labels. Veto if either excluded label scores at least as high. NLI team also requires entailment >= .8. E5 alone uses the same veto and gap. Compare E5 gap at each team's volume on eligible proposals before NLI. Break ties in panel order. No tuning.",
        "primary": "Descriptions plus veto and NLI against original team and E5 controls. Report correct, false, coverage, supported recall, false accepts on both kinds of missing tasks, paired changes and utility correct minus 49 times errors. Diagnose all original errors. Require >=98% precision with nonzero coverage and higher utility than controls separately on both MInDS locales for any follow-up. No promotion.",
        "execution": "MCP stdio, unshared network. Per block of 16, each strategy <=34 steps, <=240 seconds, one thread and 3072 MiB per sequential call. Full paired pass on every block, then rerun the selective consumer on the first and last blocks of each panel, and on every MInDS block. No model selection by reference data.",
    }


def exposed(panel, n):
    return panel.startswith("minds-") or n in (0, 112)


async def evaluate(session, panel, texts, live):
    allowed, excluded = catalog(panel)
    lang = panel.split("-")[1]
    calls = []

    async def invoke(req):
        start = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        cap = req["capabilities"][0]
        ex = out["execution"]
        info = out["evidence"][0]["provenance"]
        require(
            out["status"] == "ok"
            and ex["steps"] == [cap]
            and ex["models_loaded"] == 1
            and ex["generative_calls"] == 0
            and ex["steps_used"] == len(req["inputs"].get("claim_pairs", [0]))
            and info["model"] == t.MODEL[cap]
            and info["revision"] == t.m.PINS[t.MODEL[cap]],
            "Execution",
        )
        calls.append(
            [cap, ex["steps_used"], time.monotonic() - start, ex["peak_tree_rss_kib"]]
        )
        return out

    args = (invoke, texts, allowed, excluded, lang, POLICY)
    signals = await asyncio.wait_for(measure(*args), 240)
    decisions = [decide(s, tuple(allowed), len(allowed)) for s in signals]
    result = {"signals": signals, "decisions": decisions, "paired": calls}
    if live:
        calls = []
        actual = await review(*args, seconds=240)
        require(actual == decisions, "Selective calls changed suggestions")
        result["selective"] = calls
    return result


async def run(data, plan):
    require(plan == json.loads(PLAN.read_bytes()), "Frozen plan")
    async with server() as (session, version):
        require(version == "2025-11-25", "Protocol")
        for panel, items in data.items():
            for n in range(0, len(items), SIZE):
                path = ROOT / f"{panel}-{n}.json"
                block = items[n : n + SIZE]
                key = seal([panel, n, block, digest(PLAN)])
                if path.exists():
                    require(json.loads(path.read_bytes())["key"] == key, "Stale data")
                    continue
                row = await evaluate(
                    session, panel, [r[2] for r in block], exposed(panel, n)
                )
                with path.open("x") as f:
                    print(json.dumps({"key": key, **row}), file=f)
                print(path.name, flush=True)


if __name__ == "__main__":
    with (ROOT / "lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data, sources = inventory()
        plan = freeze(data, sources)
        if sys.argv[1] == "pin":
            with PLAN.open("x") as f:
                print(json.dumps(plan, indent=2, ensure_ascii=False), file=f)
        elif sys.argv[1] == "run":
            asyncio.run(run(data, plan))
