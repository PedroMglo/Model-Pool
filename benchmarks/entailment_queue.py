"""Audit a third neural reviewer over frozen pairs, without altering the aligner."""

import asyncio
import fcntl
import json
import os
import sys
import time
from collections import Counter, defaultdict

import balance_transfer as repeat
import balance_trial as trial
from balance_review import review
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from inference_transfer import MODEL, REV, read, save
from isolation_probe import connect

from examples.bilingual_entailment import assess, order
from examples.pair_review_queue import queues
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1"
WORK = ROOT / "translation-review"
PLAN = HERE / "entailment-queue-plan.json"
PRED = WORK / "scores.json"
RECEIPT = WORK / "seal.json"
WHEEL = ROOT / "rateproof/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
HISTORY = HERE / "results/balance-review.json"


def panels():
    for label, study in (("initial", trial.index.study), ("repeat", repeat.study)):
        with study():
            pin = read(trial.PLAN)
            report = read(trial.REPORT if label == "initial" else repeat.REPORT)
            pred = read(trial.PRED)
            require(
                report["plan"] == digest(trial.PLAN)
                and report["receipt"] == digest(trial.SEAL)
                and read(trial.SEAL)["output"] == digest(trial.PRED),
                "Pair receipts",
            )
            settings = pin["arms"][trial.PRIMARY]
            _, rows = trial.index.build.inventory()
            values, _ = trial.prior.index(rows)
            for app, block, view, x, y in trial.prior.groups(rows):
                key = f"{app}/{block}/{view}"
                spaces = trial.calibration.old.space(values, app, x, y)
                ranks = queues(
                    [spaces[m] for m in settings["models"]], **settings["params"]
                )
                links = ranks["proposal"]
                require(
                    set(links)
                    == set(
                        map(tuple, pred["outputs"][key]["arms"][trial.PRIMARY]["links"])
                    ),
                    "Original proposals",
                )
                texts = {
                    (i, j): (rows[app][x[i]][0], rows[app][y[j]][1]) for i, j in links
                }
                yield label, key, ranks, texts, x, y


def inputs():
    return sorted(
        {pair for _, _, _, pairs, _, _ in panels() for pair in pairs.values()}, key=seal
    )


def plan(pairs):
    verify()
    wheel = read(HERE / "results/delivery-rateproof.json")["archive"]
    model = verify_artifacts(MODEL)
    require(
        check_install(WHEEL, wheel) == 56
        and model["status"] == "ok"
        and model["revision"] == REV,
        "Installation",
    )
    return {
        "protocol": LOCK,
        "network": network(),
        "wheel": wheel,
        "model": MODEL,
        "revision": REV,
        "history": digest(HISTORY),
        "pairs": seal(pairs),
        "unique": len(pairs),
        "adapters": {
            k: digest(HERE / k)
            for k in (
                "entailment_queue.py",
                "../examples/bilingual_entailment.py",
                "../examples/paired_claims.py",
                "../examples/pair_review_queue.py",
                "balance_review.py",
                "balance_transfer.py",
                "balance_trial.py",
                "inference_transfer.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "context_migration.py",
                "check.py",
            )
        },
        "primary": "fused/10",
        "max_seconds": 1200,
        "scope": "Diagnostic only. Existing balanced-team and fixed-local proposals from the initial and repeat trials. All four dependent views. Deduplicate exact text pairs globally only for the third reviewer. Exchange no labels. Two multilingual NLI directions per pair, 32 pairs per request, 90 seconds, one CPU thread, 3072 MiB. Compare equal rank sum of proposal uncertainty and weaker entailment against both directions and all prior orders at identical review volumes. Require strictly more errors found than any control on partial in each cohort at 10%, no loss on complete. Report 5%, 20%, 50% separately. Simulated review, no promotion or new independent data.",
    }


async def run(pairs, pin):
    require(pin == read(PLAN), "Frozen design")
    events = WORK / "events"
    require(not events.exists() and not PRED.exists(), "Use a fresh destination")
    start = time.monotonic()
    costs = []
    async with connect(
        {
            "MODEL_POOL_TEST_EVENTS": str(events),
            "PYTHONPATH": str(HERE / "observation"),
        },
        [str(HERE.parent), "pair-review"],
    ) as client:

        async def submit(q):
            n = len(q["inputs"]["claim_pairs"])
            t = time.monotonic()
            out = await client.tool("analyze", request=q)
            wall = time.monotonic() - t
            ex = out["execution"]
            require(
                out["status"] == "ok"
                and ex["steps"] == ["verify_claim"]
                and ex["steps_used"] == n
                and ex["models_loaded"] == 1
                and ex["generative_calls"] == 0
                and 0 < ex["peak_tree_rss_kib"] <= 3072 * 1024
                and 0 < wall <= 90,
                "Work or cost",
            )
            provenance = out["evidence"][0]["provenance"]
            require(
                provenance["model"] == MODEL and provenance["revision"] == REV,
                "Reviewer",
            )
            costs.append(
                {
                    "request": seal(q),
                    "steps": n,
                    "seconds": wall,
                    "kib": ex["peak_tree_rss_kib"],
                    "evidence": seal(out["evidence"]),
                }
            )
            return out

        scores = await assess(submit, pairs)
    elapsed = time.monotonic() - start
    counts = Counter(events.read_text().splitlines())
    require(
        counts == {"started": 1 + len(costs), "server": 1, "worker": len(costs)}
        and elapsed <= pin["max_seconds"]
        and plan(inputs()) == pin,
        "Events or drift",
    )
    save(PRED, {"costs": costs, "scores": scores, "events": counts, "seconds": elapsed})
    save(RECEIPT, {"plan": digest(PLAN), "scores": digest(PRED)})


def score(pairs, pin):
    require(
        pin == read(PLAN)
        and read(RECEIPT) == {"plan": digest(PLAN), "scores": digest(PRED)},
        "Changed evidence",
    )
    raw = read(PRED)
    scores = dict(zip(pairs, raw["scores"], strict=True))
    costs = raw["costs"]
    require(sum(c["steps"] for c in costs) == 2 * len(pairs), "Charged reviews")
    result = defaultdict(lambda: defaultdict(Counter))
    archive = read(HISTORY)
    for label, key, ranks, texts, x, y in panels():
        app, _, view = key.split("/")
        methods = order(ranks, {edge: scores[pair] for edge, pair in texts.items()})
        errors = {(i, j) for i, j in texts if x[i] != y[j]}
        cells = review(methods, errors)
        for group in (app, "all"):
            bucket = result[f"{label}/{group}/{view}"]
            for method, counts in cells.items():
                bucket[method].update(counts)
    for label in ("initial", "repeat"):
        for key, prior in archive[label]["cells"].items():
            require(
                all(result[f"{label}/{key}"][k] == v for k, v in prior.items()),
                "Original inspection quotas",
            )
    support = {}
    for cohort in ("initial", "repeat"):
        for view in ("partial", "complete"):
            methods = result[f"{cohort}/all/{view}"]
            best = max(
                v["caught"]
                for k, v in methods.items()
                if k.endswith("/10") and k != pin["primary"]
            )
            primary = methods[pin["primary"]]["caught"]
            support[cohort + "/" + view] = {
                "best": best,
                "primary": primary,
                "passed": primary > best if view == "partial" else primary >= best,
            }
    return {
        "plan": digest(PLAN),
        "receipt": digest(RECEIPT),
        "decisions": support,
        "cells": result,
        "promotion": False,
        "events": raw["events"],
        "seconds": raw["seconds"],
        "peak_kib": max(c["kib"] for c in costs),
        "steps": 2 * len(pairs),
    }


if __name__ == "__main__":
    os.umask(0o077)
    with (WORK / "lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pairs = inputs()
        pin = plan(pairs)
        if sys.argv[1:] == ["pin"]:
            save(PLAN, pin)
        elif sys.argv[1:] == ["run"]:
            asyncio.run(run(pairs, pin))
        elif sys.argv[1:] == ["score"]:
            print(
                json.dumps(score(pairs, pin), sort_keys=True, indent=2, allow_nan=False)
            )
        else:
            raise SystemExit(2)
