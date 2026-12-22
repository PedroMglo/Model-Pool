"""Build a sealed MCP passage index without proposing or judging pairs."""

import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import price_transfer as previous
import title_vectors as vectors
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.qualification import seal

ROOT = previous.ROOT.parent / "reciprocal"
WORK = ROOT / "vectors"
PLAN = HERE / "reciprocal-vectors-plan.json"
APPS = ["gnome-disk-utility", "gawk", "kio6"]
PRIOR = (*previous.PRIOR, (previous.PLAN, previous.ROOT / "inputs"))
SIZE = 80
BLOCKS = 3
JOBS = 5


def inventory():
    with patch.multiple(previous.t, ROOT=ROOT, NAMES=APPS, PREVIOUS=PRIOR):
        spec, rows = previous.t.inventory()
    for name in APPS:
        kept = [k for k, pair in rows[name].items() if max(map(len, pair)) <= 149]
        keys = sorted(kept, key=lambda k: seal(["reciprocal", k]))[: 2 * SIZE * BLOCKS]
        require(len(keys) == 2 * SIZE * BLOCKS, "Population")
        spec[name].update(short=len(kept), selected=len(keys), partition=seal(keys))
        rows[name] = {k: rows[name][k] for k in keys}
    return spec, rows


def batches(rows):
    for name, pairs in rows.items():
        for side in range(2):
            keys = sorted(pairs, key=lambda k: seal([name, side, k]))
            if not side:
                source = set(list(pairs)[::2])
                keys = [k for k in keys if k in source]
            for start in range(0, len(keys), 16):
                group = keys[start : start + 16]
                for model in vectors.NAMES:
                    yield (
                        name,
                        side,
                        group,
                        (
                            model,
                            "passage",
                            start,
                            [pairs[k][side] for k in group],
                            start == 0,
                        ),
                    )


def plan():
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "pair-review", "Consumer")
    spec, rows = inventory()
    with vectors.bitext.store(vectors.NAMES):
        for model in vectors.NAMES:
            item = vectors.verify_artifacts(model)
            require(
                item["status"] == "ok"
                and item["revision"] == vectors.bitext.PINS[model],
                "Model",
            )
        engine = vectors.fingerprint()
    return {
        "protocol": LOCK,
        "network": network(),
        "engine": engine,
        "python": sys.version,
        "consumer": "pair-review",
        "sources": spec,
        "models": {k: vectors.bitext.PINS[k] for k in vectors.NAMES},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "reciprocal_vectors.py",
                "price_transfer.py",
                "title_vectors.py",
                "entity_validation.py",
                "horizon_trial.py",
                "bitext.py",
                "disconnected_trial.py",
                "check.py",
                "retrieval_diagnostic.py",
                "localization.py",
                "link_cost_trial.py",
                "assignment_trial.py",
                "results/delivery-parallelrank.json",
                *(p.name for p, _ in PRIOR),
            )
        },
        "policy": vectors.POLICY,
        "jobs": JOBS,
        "tasks": seal(list(batches(rows))),
        "scope": "Private offline passage index only. Exclude both languages from 27 earlier catalogs and ambiguous pairs. Sample 480 short pairs per application by hash. Encode 240 English sources and 480 Portuguese candidates independently shuffled per language. Preview each batch and check CLI and PT/EN ask for first batches in both languages per model and app. No retries. Score only after a separate precommit.",
    }


def task_path(i):
    return WORK / f"{i}.json"


def worker(items):
    with patch.object(vectors, "WORK", WORK):
        vectors.execute(items)


def run():
    start = time.monotonic()
    pin = plan()
    require(pin == previous.b.read(PLAN), "Plan drift")
    _, rows = inventory()
    jobs = list(enumerate(t[-1] for t in batches(rows)))
    WORK.mkdir()
    with ProcessPoolExecutor(JOBS) as pool:
        list(pool.map(worker, [jobs[i::JOBS] for i in range(JOBS)]))
    require(plan() == pin, "Drift")
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "seconds": time.monotonic() - start,
            "files": {task_path(i).name: digest(task_path(i)) for i, _ in jobs},
        },
    )


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        save(PLAN, plan())
    elif sys.argv[1] == "run":
        run()
    else:
        raise SystemExit(2)
