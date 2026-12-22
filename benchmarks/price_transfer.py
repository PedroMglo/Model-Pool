"""Prospective alignment comparison on three additional installed Portuguese catalogs."""

import asyncio
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import belebele as b
import certainty_trial as c
import link_cost_trial as t
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network

from model_pool_mcp.qualification import seal

ROOT = t.ROOT.parent / "price-transfer"
WORK = ROOT / "predictions"
PLAN = HERE / "price-transfer-plan.json"
NAMES = ["gnome-maps", "nano", "ktexteditor6"]
PRIOR = (*c.PRIOR, (c.PLAN, c.ROOT / "inputs"))
ARMS = ["lexical", *b.bitext.ENCODERS, "assignment"]
VIEWS = ("partial", "complete", "disjoint")
SIZE = 80
LIMIT = 1200


def inventory():
    with patch.multiple(t, ROOT=ROOT, NAMES=NAMES, PREVIOUS=PRIOR):
        spec, rows = t.inventory()
    groups = {}
    for name, pairs in rows.items():
        order = sorted(pairs, key=lambda k: seal(["transfer", k]))
        left = sorted(order[:SIZE])
        extra = order[SIZE : 2 * SIZE]
        require(len(extra) == SIZE, "Insufficient rows")
        views = {}
        for view, right in [
            ("complete", left),
            ("partial", [k for i, k in enumerate(left) if i % 5] + extra[: SIZE // 5]),
            ("disjoint", extra),
        ]:
            candidates = sorted(right, key=lambda k: seal(["transfer-target", k]))
            require(len(candidates) == SIZE and left != candidates, "Candidates")
            views[view] = (left, candidates)
        spec[name]["partition"] = seal(views)
        groups[name] = views
    return spec, rows, groups


def freeze():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "price-transfer", "Consumer")
    spec, _, _ = inventory()
    with b.bitext.store(b.bitext.ENCODERS):
        for name in b.bitext.ENCODERS:
            info = b.verify_artifacts(name)
            require(
                info["status"] == "ok" and info["revision"] == b.bitext.PINS[name],
                "Weights",
            )
        engine = b.fingerprint()
    helpers = [
        "price_transfer.py",
        "belebele.py",
        "belebele_score.py",
        "localization.py",
        "link_cost_trial.py",
        "assignment_trial.py",
        "cascade_trial.py",
        "overlap_trial.py",
        "certainty_trial.py",
        "bitext.py",
        "check.py",
        "disconnected_trial.py",
        "olm_review.py",
        "results/fitcost.json",
        *[p.name for p, _ in PRIOR],
    ]
    return {
        "protocol": LOCK,
        "network": network(),
        "engine": engine,
        "consumer": "price-transfer",
        "models": {k: b.bitext.PINS[k] for k in b.bitext.ENCODERS},
        "helpers": {k: digest(HERE / k) for k in helpers},
        "sources": spec,
        "views": list(VIEWS),
        "arms": ARMS,
        "limit_seconds": LIMIT,
        "settings": {a: b.config(a) for a in ARMS if a != "lexical"},
        "design": "New applications after the retrospective fitcost study. Test fixed assignment against each single encoder, lexical matches and deferring all. Exclude ambiguous entries, unchanged translations and either side of eligible pairs in 24 prior catalogs. Sample 80 sources by hash in each application. Partial replaces every fifth target, complete retains all, disjoint replaces all from the same application. Views are paired, never independent. Rotate views and methods. One offline MCP session per application, up to three concurrent. No retries. Verify previews and exclusions. Ask PT/EN and CLI parity for assignment on each partial view. Seal all predictions before scoring.",
        "metrics": "Primary partial loss per source = (10 wrong + omitted available) / 80. Require strictly lower loss than both singles, lexical and defer-all in every application. Also require >=98% precision, >=50% coverage and <=0.5 loss per source for partial and complete, no links on disjoint, no failures or parity drift. Report actual costs, changes at price 1, common and unique errors. No promotion.",
    }


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


async def run(index):
    pin = b.read(PLAN)
    name = NAMES[index]
    _, data, groups = inventory()
    rows = data[name]
    cases = {}
    with b.bitext.store(b.bitext.ENCODERS) as home:
        require(
            b.fingerprint() == pin["engine"] and network() == pin["network"], "Engine"
        )
        async with server() as (client, protocol):
            specs = await call(client, "capabilities", {})
            require(
                "assignment" in specs["contracts"]["align"]["alignment_mode"],
                "Discovery",
            )
            start = time.monotonic()
            for j, view in enumerate(VIEWS[index:] + VIEWS[:index]):
                a, z = groups[name][view]
                left = [rows[k][0] for k in a]
                right = [rows[k][1] for k in z]
                refs = []
                cases[view] = {}
                try:
                    for side, values in enumerate((left, right)):
                        path = home / f"{side}.txt"
                        path.write_text("\n".join(values))
                        refs.append(b.grant(path, ttl=LIMIT)["file_ref"])
                    pos = (index + j) % len(ARMS)
                    for arm in ARMS[pos:] + ARMS[:pos]:
                        row = await b.measure(
                            client,
                            refs,
                            arm,
                            left,
                            right,
                            view == "partial" and arm == "assignment",
                            str(home),
                        )
                        cases[view][arm] = row
                        print(
                            name,
                            view,
                            arm,
                            round(row["seconds"], 2),
                            row.get("error"),
                            file=sys.stderr,
                            flush=True,
                        )
                finally:
                    for token in refs:
                        b.revoke(token)
            elapsed = time.monotonic() - start
            require(elapsed < LIMIT, "Deadline")
            save(
                WORK / name, {"protocol": protocol, "elapsed": elapsed, "cases": cases}
            )
        require(b.fingerprint() == pin["engine"], "Drift")


def batch(index):
    asyncio.run(run(index))


def receipt():
    return {"plan": digest(PLAN), "predictions": {k: digest(WORK / k) for k in NAMES}}


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        require(freeze() == b.read(PLAN), "Plan")
        WORK.mkdir()
        with ProcessPoolExecutor(3) as pool:
            list(pool.map(batch, range(len(NAMES))))
        require(freeze() == b.read(PLAN), "Drift")
        save(WORK / "seal", receipt())
    else:
        raise ValueError("Action")
