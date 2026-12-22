"""Prospective consumer-side alignment from independently encoded MCP passages."""

import math
import sys
import time
from collections import Counter

import reciprocal_dev as dev
import reciprocal_vectors as build
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from examples import reciprocal_match as matching
from model_pool_mcp.alignment_policy import selection
from model_pool_mcp.contracts import PoolError
from model_pool_mcp.qualification import seal
from model_pool_mcp.search import _cascade_pairs, _cosines, _reciprocal

PLAN = HERE / "reciprocal-plan.json"
PREDICTIONS = build.ROOT / "predictions.json"
RECEIPT = build.ROOT / "pairs.seal"
DEV = HERE / "results/reciprocal-dev.json"
MODELS = build.vectors.NAMES
VIEWS = {"partial": 64, "complete": 80, "sparse": 16, "disjoint": 0}


def groups(rows):
    for name, pairs in rows.items():
        ids = list(pairs)
        for block in range(build.BLOCKS):
            sample = ids[2 * build.SIZE * block : 2 * build.SIZE * (block + 1)]
            left = sorted(sample[::2], key=lambda k: seal(["source", k]))
            spare = sample[1::2]
            for view, n in VIEWS.items():
                right = sorted(left[:n] + spare[n:], key=lambda k: seal(["target", k]))
                # Shuffle source order independently of whether a partner is present.
                yield name, block, view, sorted(left), right


def plan():
    verify()
    require(build.plan() == read(build.PLAN), "Index configuration")
    _, rows = build.inventory()
    devdata = read(DEV)
    require(
        all(digest(HERE / k) == v for k, v in devdata["programs"].items()),
        "Calibration",
    )
    return {
        "protocol": LOCK,
        "network": network(),
        "inputs": digest(build.PLAN),
        "index": digest(build.WORK / "seal"),
        "development": digest(DEV),
        "adapter": digest(HERE / "reciprocal_trial.py"),
        "views": VIEWS,
        "partition": seal(list(groups(rows))),
        "arms": {
            f"{arm}-{policy}": row[policy]["params"]
            for arm, row in devdata["arms"].items()
            for policy in ("best", "cost")
        },
        "controls": [
            "defer",
            "lexical",
            "raw-e5",
            "raw-mini",
            "consensus",
            "cascade",
            "margin",
        ],
        "design": "Three new catalogs, three disjoint blocks of 80 per app. Same sources across views, replace missing partners from the same application. Identical offline cached MCP passage vectors. Recompute native matrix rules in consumer, no direct align claims. Equal ceiling per view of 20 batches of 16 for 80+80 passages, 60s/3500MiB/one thread per batch, no new model calls. Shared build cost separately. Freeze links before scoring. No tuning.",
        "decision": "Primary team-best. Require >=98% precision and >=50% source coverage on partial and complete in EACH application, no disjoint links, strictly lower loss on partial than every individual variant, lexical and defer. Charge 10 per wrong and one per skipped available. Compare other teams, paired gains and losses and report sparse stress separately. Cost-only settings are diagnostics. No automatic promotion.",
    }


def index(rows):
    receipt = read(build.WORK / "seal")
    require(receipt["plan"] == digest(build.PLAN), "Index plan")
    values = {}
    costs = {name: Counter() for name in MODELS}
    ids = {}
    files = {}
    for i, (app, side, keys, task) in enumerate(build.batches(rows)):
        path = build.task_path(i)
        files[path.name] = digest(path)
        require(files[path.name] == receipt["files"][path.name], "Index digest")
        batch = read(path)
        name = task[0]
        r = batch["result"]
        require(
            batch["input"] == seal(task)
            and batch["calls"] == (4 if task[-1] else 1)
            and 0 < batch["analyze_seconds"] <= 60
            and 0 < batch["peak"] <= 3500 * 1024
            and r["role"] == "passage"
            and r["dimension"] == 384
            and ids.setdefault(name, r["representation_id"]) == r["representation_id"],
            "Batch",
        )
        for key, v in zip(keys, r["vectors"], strict=True):
            loc = app, side, name, key
            norm = math.hypot(*v)
            require(
                loc not in values and len(v) == 384 and abs(norm - 1) < 1e-4,
                "Invalid passage",
            )
            values[loc] = [x / norm for x in v]
        c = costs[name]
        c.update(
            analyze=1,
            parity=batch["calls"] - 1,
            seconds=batch["analyze_seconds"],
            texts=len(keys),
        )
        c["peak_kib"] = max(c["peak_kib"], batch["peak"])
    require(files == receipt["files"] and len(set(ids.values())) == 2, "Inventory")
    return values, {"costs": costs, "elapsed": receipt["seconds"], "spaces": ids}


def proposals(matrices, left, right, params):
    a, b = (matrices[k] for k in MODELS)
    mean = [
        [(x + y) / 2 for x, y in zip(r, s, strict=True)]
        for r, s in zip(a, b, strict=True)
    ]
    anchors, extra, _ = _cascade_pairs(a, b, mean)
    try:
        guarded, _, _ = dev.archive.dev.paired(matrices, selection(10, "margin"))
    except PoolError as exc:
        if exc.code != "insufficient_alignment_support":
            raise
        guarded = {}
    return {
        "defer": set(),
        "lexical": set(map(tuple, build.vectors.bitext.lexical(left, right))),
        "raw-e5": _reciprocal(a),
        "raw-mini": _reciprocal(b),
        "consensus": _reciprocal(a, True) & _reciprocal(b, True),
        "cascade": anchors | extra,
        "margin": set(guarded),
        **{k: matching.match(matrices, **p) for k, p in params.items()},
    }


def predict(pin, rows):
    values, cost = index(rows)
    cases = {}
    for name, i, view, left, right in groups(rows):
        matrices = {}
        for model in MODELS:
            a, b = (
                [values[name, side, model, key] for key in keys]
                for side, keys in enumerate((left, right))
            )
            matrices[model] = [_cosines(x, b) for x in a]
        preds = proposals(
            matrices,
            [rows[name][k][0] for k in left],
            [rows[name][k][1] for k in right],
            pin["arms"],
        )
        cases[f"{name}/{i}/{view}"] = {
            k: sorted(map(list, v)) for k, v in preds.items()
        }
    return {"index": cost, "cases": cases}


def main(mode):
    pin = plan()
    if mode == "plan":
        save(PLAN, pin)
        return
    require(pin == read(PLAN), "Plan changed")
    _, rows = build.inventory()
    start = time.monotonic()
    predictions = predict(pin, rows)
    require(pin == plan(), "Final drift")
    if mode == "run":
        save(PREDICTIONS, predictions)
        save(
            RECEIPT,
            {
                "seconds": time.monotonic() - start,
                "predictions": digest(PREDICTIONS),
                "plan": digest(PLAN),
            },
        )
    else:
        require(
            mode == "check"
            and read(RECEIPT)["plan"] == digest(PLAN)
            and read(RECEIPT)["predictions"] == digest(PREDICTIONS)
            and read(PREDICTIONS) == predictions,
            "Changed matches",
        )


if __name__ == "__main__":
    main(sys.argv[1])
