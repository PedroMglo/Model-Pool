"""Evaluate the order of anonymous prefix checks on previously sealed rankings."""

import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import banking_missing as bank
import clinc_trial as clinc
import reserved_score as audit
import reserved_trial as trial
from check import HERE, digest, require, server
from disconnected_trial import network
from horizon_trial import save
from squad_context import read
from title_rank import checked

from examples.reserved_order import ReviewOrder, support
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = trial.ROOT / "order"
PLAN = HERE / "reserved-order-plan.json"
SIZES = {"banking77": 3080, "clinc": 5500, **trial.LOCALES}
COSTS = ((1, 1), (1, 2), (2, 1))
TIME = 1200
DONE = ROOT / "sealed.json"


def pin():
    require(trial.pin() == read(trial.PLAN), "Trial identity")
    require(
        Path(os.environ["MODEL_POOL_HOME"]) == ROOT / "empty"
        and not (ROOT / "empty/models").exists(),
        "Store",
    )
    return {
        "guard": digest(trial.PLAN),
        "engine": fingerprint(),
        "sizes": SIZES,
        "helpers": {
            p: digest(HERE / p)
            for p in (
                "reserved_order.py",
                "../examples/reserved_order.py",
                "banking_read.py",
                "clinc_read.py",
                "clinc_vectors.py",
                "clinc_trial.py",
            )
        },
        "archives": {
            name: {
                "predictions": digest(m.FILE),
                "vectors": digest(m.build.WORK / "seal"),
                "plan": digest(m.PLAN),
            }
            for name, m in [("banking77", bank), ("clinc", clinc)]
        },
        "costs": [list(c) for c in COSTS],
        "seconds_per_population": TIME,
        "design": "Open catalogues only. Reconstruct the prior BM25, E5, MiniLM ranks. Check BM25 protected groups via MCP for each request. When still possible check both encoder orders in separate calls. Preserve original fusion order. Diagnostic PT/EN ask and CLI plus critical stop at each new depth per population. No fresh model call, target labels or retries.",
        "rule": "Fit lookup order on Banking77 alone. Choose higher historical probability of disqualifying the ballot per unit cost. Condition on leading label support among top eight BM25, pool strata below 32. Ties prefer cheaper then E5. CLINC and both MInDS languages untouched by fitting.",
        "metric": "Primary estimated query count with equal unit prices. Also price ratios 1:2 and 2:1, no batch or latency claim. Require no lost original proposal and conditional order strictly cheaper than both fixed orders and global in every transfer before further investigation. Already known populations, no promotion.",
    }


def supervised(name):
    banking = name == "banking77"
    m = bank if banking else clinc
    reference = read(
        HERE / "results" / ("banking-missing.json" if banking else "clinc.json")
    )
    previous = checked(m.FILE, reference["seal" if banking else "proposals"])
    parts = m.build.inventory()
    training = m.build.column("train", "label" if banking else "intent")
    excluded = bank.removed() if banking else [clinc.build.OUTSIDE]
    keep = [v not in excluded for v in training.values()]
    arm = previous if banking else previous["arms"]["known"]
    require(
        previous["plan"] == digest(m.PLAN)
        and previous["queries"] == seal(list(parts["query"]))
        and list(training) == list(parts["passage"])
        and arm["partition"] == seal(keep),
        "Population",
    )
    docs = [parts["passage"][i] for i, v in training.items() if v not in excluded]
    voter = trial.ReservedReview(
        docs, [v for v in training.values() if v not in excluded]
    )
    sparse = trial.FieldSearch(docs)
    series = [[sparse.search(text, limit=16) for text in parts["query"].values()]]
    buckets = m.build.audit(parts)[0]
    for model in trial.MODELS:
        packs = buckets[model]
        index = trial.SemanticIndex(
            bank.filter_batches(packs["passage"], keep), size=len(docs)
        )
        series.append(
            [
                r
                for p in packs["query"]
                for r in index.search(checked(*p)["result"], limit=16)
            ]
        )
    for k, prior, *ranks in zip(parts["query"], arm["guesses"], *series, strict=True):
        if not banking:
            require(
                all(
                    prior["top"][key] == [voter.labels[i] for i in r[:8]]
                    for key, r in zip(trial.source.NAMES, ranks, strict=True)
                ),
                "Original prefixes",
            )
        yield k, voter, ranks, prior["labels"][trial.source.PRIMARY]


def cases(name):
    if name not in trial.LOCALES:
        yield from supervised(name)
        return
    for locale, _, voter, _, ref, *_ in trial.inventories():
        if locale == name:
            for k, r in ref["rows"].items():
                yield (
                    k,
                    voter,
                    [r["singles"][x] for x in trial.source.NAMES],
                    r["labels"][trial.source.PRIMARY],
                )


def branches(rows, stop):
    if stop:
        return [rows[:1]]
    return [rows[:1], [rows[0], rows[1]], [rows[0], rows[2]]]


async def collect(name):
    begin = time.monotonic()
    evidence = []
    parity = set()
    async with server() as (s, _):
        caps = await trial.call(s, "capabilities", {})
        require("reserved_unanimity" in caps["contracts"]["rerank"], "Discovery")
        for key, voter, rows, _ in cases(name):
            scope = seal([name, key, rows])
            proofs = []
            for n, prefix in enumerate(branches(rows, False)):
                stop, h = await trial.decide(s, voter, prefix, scope, n not in parity)
                parity.add(n)
                proofs.append([stop, h])
                if n == 0 and stop:
                    break
            evidence.append(proofs)
    elapsed = time.monotonic() - begin
    require(
        len(evidence) == SIZES[name] and parity == {0, 1, 2} and elapsed <= TIME,
        "Population budget",
    )
    path = ROOT / f"{name}.json"
    save(path, {"rows": evidence, "seconds": elapsed})
    print(name, len(evidence), round(elapsed, 3), flush=True)
    return digest(path)


def recount(name, stamp):
    data = checked(ROOT / f"{name}.json", stamp)
    require(
        0 < data["seconds"] <= TIME and len(data["rows"]) == SIZES[name], "Coverage"
    )
    history = []
    proposals = lost = 0
    for (key, voter, rows, prior), proofs in zip(
        cases(name), data["rows"], strict=True
    ):
        scope = seal([name, key, rows])
        stop = audit.conflict(voter, rows[:1])
        prefixes = branches(rows, stop)
        require(
            proofs
            == [
                [audit.conflict(voter, r), audit.proof(voter, r, scope)]
                for r in prefixes
            ],
            "Guard replay",
        )
        proposal = audit.ballot(voter, rows)
        require(proposal == prior, "Full proposal changed")
        proposals += int(proposal is not None)
        lost += int(proposal is not None and any(p[0] for p in proofs))
        if not stop:
            history.append((support(voter, rows[0]), proofs[1][0], proofs[2][0]))
    return history, {
        "cases": SIZES[name],
        "lexical_stops": SIZES[name] - len(history),
        "proposals": proposals,
        "lost": lost,
        "guard_calls": SIZES[name] + 2 * len(history),
    }


def prices(policy, history, costs):
    table = {}
    global_order = policy.choose(None, costs)
    for method in ("e5", "minilm", "global", "conditional"):
        first = Counter()
        units = lookups = 0
        for level, a, b in history:
            k = {
                "e5": 0,
                "minilm": 1,
                "global": global_order,
                "conditional": policy.choose(level, costs),
            }[method]
            first[k] += 1
            rest = int(not (a, b)[k])
            units += costs[k] + rest * costs[1 - k]
            lookups += 1 + rest
        table[method] = {
            "units": units,
            "queries": lookups,
            "e5_first": first[0],
            "minilm_first": first[1],
        }
    return table


def report():
    plan = pin()
    stamp = read(DONE)
    require(
        plan == read(PLAN)
        and stamp["plan"] == digest(PLAN)
        and set(stamp["hashes"]) == set(SIZES),
        "Plan drift",
    )
    result = {}
    better = True
    for name in SIZES:
        history, r = recount(name, stamp["hashes"][name])
        if name == "banking77":
            policy = ReviewOrder(history)
        r["prices"] = {f"{a}:{b}": prices(policy, history, (a, b)) for a, b in COSTS}
        primary = r["prices"]["1:1"]
        if name != "banking77":
            better &= all(
                primary["conditional"]["units"] < primary[k]["units"]
                for k in ("global", "e5", "minilm")
            )
        result[name] = r
    safe = not any(r["lost"] for r in result.values())
    return {
        "plan": digest(PLAN),
        "seal": digest(DONE),
        "preserved": safe,
        "conditional_gain": safe and better,
        "results": result,
        "promotion": False,
    }


def main(action):
    network()
    if action == "pin":
        save(PLAN, pin())
    elif action == "run":
        config = pin()
        require(config == read(PLAN), "Plan")
        save(ROOT / "started", {"plan": digest(PLAN)})
        hashes = {name: asyncio.run(collect(name)) for name in SIZES}
        require(pin() == config, "Drift")
        save(DONE, {"plan": digest(PLAN), "hashes": hashes})
    elif action == "score":
        print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
    else:
        raise ValueError("Action")


if __name__ == "__main__":
    main(sys.argv[1])
