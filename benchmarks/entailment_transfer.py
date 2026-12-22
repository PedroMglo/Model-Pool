"""Prospective transfer of the fixed review queue on six disjoint catalogues."""

import asyncio
import fcntl
import sys
from contextlib import contextmanager
from unittest.mock import patch

import balance_repeat as earlier
import entailment_queue as experiment
import reciprocal_vectors as build
from check import HERE, digest, require
from context_migration import check_install
from inference_transfer import read, save
from reciprocal_trial import groups, index

from examples.pair_review_queue import queues
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = experiment.ROOT / "review-transfer"
PLAN = HERE / "entailment-transfer-plan.json"
APPS = ["ibus-typing-booster", "evolution-ews", "libhandy", "seahorse", "xz", "systemd"]
PRIOR = (*earlier.PRIOR, (earlier.INDEX, earlier.ROOT / "inputs"))
HISTORY = HERE / "results/entailment-queue.json"


def pin():
    spec = earlier.index.original.ORIGINAL()
    rev = verify_artifacts(experiment.MODEL)
    require(rev["status"] == "ok" and rev["revision"] == experiment.REV, "NLI")
    require(
        check_install(
            experiment.WHEEL, read(HERE / "results/delivery-rateproof.json")["archive"]
        )
        == 56,
        "Installation",
    )
    used = {name for p, _ in PRIOR for name in read(p)["sources"]}
    require(
        len(used) == 75 and not used.intersection(APPS) and len(APPS) == 6,
        "Fresh catalogues",
    )
    spec.update(
        wheel=digest(experiment.WHEEL),
        reviewer=experiment.MODEL,
        revision=experiment.REV,
        excluded_catalogs=len(used),
        blocks=1,
        original=digest(HISTORY),
        settings=read(earlier.PLAN)["arms"]["fixed-local"],
        primary="fused/10",
        views={"partial": 64, "complete": 80, "sparse": 16, "disjoint": 0},
        scope="Six new disjoint UI catalogues. Independent ordering of 80 English and 160 Portuguese passages per application. Exclude ambiguous strings and prior inventories in either language. Same 80 English sources per view. Reuse earlier fixed-local gate and frozen nine priority rules, with identical suggestions and ceil quotas per panel. Deduplicate identical proposed texts before multilingual NLI in both directions. No labels to models. Seal vectors, then proposed links, then NLI outputs before scoring.",
        decision="At 10% inspection in partial require strictly more errors caught in aggregate than each alternative, no loss per app against any existing order, and improvement over all alternatives in at least two apps. No loss on complete. Report 5%,20%,50%,sparse and disjoint separately. Report residual precision and coverage without assuming human corrections. Under 98% precision in any nonempty partial remainder or any disjoint link blocks automation. No promotion.",
        cost="Each arm has access to the same passage index and ceiling of one bidirectional NLI pass per unique proposal. Report marginal NLI separately. 1200s per build and per review. 3 processes for index, one for NLI, one thread per request. No repeat calls on error.",
    )
    for path in (
        "entailment_transfer.py",
        "entailment_queue.py",
        "entailment-queue-plan.json",
        "balance-repeat-plan.json",
        "balance_repeat.py",
        "reciprocal_trial.py",
        "centering_dev.py",
        "../examples/bilingual_entailment.py",
        "../examples/paired_claims.py",
        "../examples/pair_review_queue.py",
        "../examples/balanced_pairs.py",
        "../examples/centered_pairs.py",
        "context_migration.py",
        "isolation_probe.py",
        "observation/sitecustomize.py",
        "balance_review.py",
        "inference_transfer.py",
    ):
        spec["helpers"][path] = digest(HERE / path)
    return spec


@contextmanager
def study():
    with (ROOT / "lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with patch.multiple(
            build,
            ROOT=ROOT,
            WORK=ROOT / "vectors",
            PRIOR=PRIOR,
            BLOCKS=1,
            APPS=APPS,
            PLAN=PLAN,
            JOBS=3,
            plan=pin,
        ):
            yield


def panels():
    spec = read(PLAN)
    _, rows = build.inventory()
    values, _ = index(rows)
    settings = spec["settings"]
    for app, block, view, x, y in groups(rows):
        space = experiment.trial.calibration.old.space(values, app, x, y)
        ranks = queues([space[m] for m in settings["models"]], **settings["params"])
        texts = {
            (i, j): (rows[app][x[i]][0], rows[app][y[j]][1])
            for i, j in ranks["proposal"]
        }
        yield "transfer", f"{app}/{block}/{view}", ranks, texts, x, y


def freeze():
    require(pin() == read(PLAN), "Index drift")
    _, rows = build.inventory()
    _, costs = index(rows)
    require(
        costs["elapsed"] <= 1200
        and all(
            r["analyze"] == 90 and r["parity"] == 36 and r["texts"] == 1440
            for r in costs["costs"].values()
        ),
        "Build costs",
    )
    results = {}
    for _, key, ranks, texts, _, _ in panels():
        results[key] = {"suggestions": ranks, "text_pairs": seal(list(texts.values()))}
    return {
        "plan": digest(PLAN),
        "index": digest(build.WORK / "seal"),
        "costs": costs,
        "panels": results,
    }


@contextmanager
def reviewer():
    with patch.multiple(
        experiment,
        WORK=ROOT,
        PLAN=ROOT / "nli-plan.json",
        PRED=ROOT / "scores.json",
        RECEIPT=ROOT / "seal.json",
        panels=panels,
    ):
        yield


if __name__ == "__main__":
    with study():
        (mode,) = sys.argv[1:]
        if mode == "pin":
            save(PLAN, pin())
        elif mode == "build":
            build.run()
        elif mode == "review":
            save(ROOT / "proposals.json", freeze())
            with reviewer():
                pairs = experiment.inputs()
                spec = experiment.plan(pairs)
                save(experiment.PLAN, spec)
                save(
                    ROOT / "proposals.seal",
                    {
                        "plan": digest(experiment.PLAN),
                        "links": digest(ROOT / "proposals.json"),
                    },
                )
                asyncio.run(experiment.run(pairs, spec))
        else:
            raise SystemExit(2)
