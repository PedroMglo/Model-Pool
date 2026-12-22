"""Audit prospective refusal only, on eight historical catalogues."""

import asyncio
import json
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

import banking_missing as bank
import bitext
import bound_check as gate
import clinc_trial as clinc
import hint_trial as hint
import minds_trial as minds
import snips_trial as snips
from check import HERE, call, digest, require, server
from horizon_trial import save
from squad_context import read
from title_rank import checked

from examples.field_search import FieldSearch
from examples.unanimous_review import UnanimousReview
from model_pool_mcp.qualification import seal

PLAN = HERE / "bound-replay-plan.json"
ROOT = gate.ROOT / "replay"
SIZES = {
    "snips": 700,
    **minds.build.SIZES,
    **{k: v[1] for k, v in hint.build.SIZES.items()},
    "banking77": 3080,
    "clinc": 5500,
}
JOBS = 4
PAIR = "bm25-e5-small.unanimous"


def plan():
    return {
        **gate.pin(
            [
                "bound_replay.py",
                "banking_missing.py",
                "banking_vectors.py",
                "banking_read.py",
                "clinc_trial.py",
                "clinc_vectors.py",
                "clinc_read.py",
                "minds_trial.py",
                "minds_vectors.py",
                "minds_read.py",
                "snips_trial.py",
            ],
            False,
        ),
        "sources": {
            k: digest(HERE / "results" / (k + ".json"))
            for k in ("snips", "banking-missing", "clinc", "minds", "hint")
        },
        "cases": SIZES,
        "jobs": JOBS,
        "seconds": 1200,
        "scope": "Diagnostic only. Full historical open catalogues. Use the restricted training examples and query order from each study. Every query goes to the installed MCP via preview and analyze. Compare diagnostic PT, EN and CLI on first and last item of each population. No model in this replay. No query labels or text supplied to bound. No retries.",
        "criterion": "Zero previously nonempty unanimous BM25+E5 proposals discarded in every population. Count potential avoided lookups separately from the fresh online measurement. Unchanged coverage and precision do not qualify any new decision.",
    }


def supervised(name):
    banking = name == "banking77"
    trial = bank if banking else clinc
    report = read(
        HERE / "results" / ("banking-missing.json" if banking else "clinc.json")
    )
    raw = checked(trial.FILE, report["seal" if banking else "proposals"])
    data = trial.build.inventory()
    training = trial.build.column("train", "label" if banking else "intent")
    excluded = bank.removed() if banking else [clinc.build.OUTSIDE]
    keep = [k not in excluded for k in training.values()]
    arm = raw if banking else raw["arms"]["known"]
    require(
        list(training) == list(data["passage"])
        and arm["partition"] == seal(keep)
        and raw["queries"] == seal(list(data["query"]))
        and raw["plan"] == digest(trial.PLAN),
        "Partition",
    )
    docs = [data["passage"][i] for i, v in training.items() if v not in excluded]
    voter = UnanimousReview(docs, [v for v in training.values() if v not in excluded])
    index = FieldSearch(docs)
    for (q, text), r in zip(data["query"].items(), arm["guesses"], strict=True):
        lex = index.search(text, limit=16)
        require(
            voter.ballot(lex[:8])[1] == r["labels"]["bm25.unanimous"],
            "Lexical proposal",
        )
        if not banking:
            require(r["top"]["bm25"] == [voter.labels[i] for i in lex[:8]], "Top")
        yield voter, lex, q, r["labels"][PAIR]


def calls(name):
    if name in ("clinc", "banking77"):
        yield from supervised(name)
    elif name in minds.build.SIZES:
        texts = minds.build.inventory()["query"]
        labels = minds.population(texts)
        require(
            digest(minds.FILE) == read(HERE / "results/minds.json")["proposals"],
            "MInDS proposals",
        )
        previous = minds.load()["results"][name]
        for f in range(5):
            support, test = minds.folds(texts, name, f)
            train = [i for i in support if labels[i] not in minds.build.withheld()]
            view = previous[str(f)]["open"]
            require(
                view["index"] == seal(train) and set(view["rows"]) == set(test), "Fold"
            )
            voter = UnanimousReview(
                [texts[i] for i in train], [labels[i] for i in train]
            )
            for q in test:
                r = view["rows"][q]
                yield voter, r["singles"]["bm25"], q, r["labels"][PAIR]
    elif name == "snips":
        stamp = read(snips.ROOT / "sealed")
        require(
            digest(snips.ROOT / "sealed") == read(HERE / "results/snips.json")["seal"],
            "Snips",
        )
        rec = checked(snips.ROOT / "pair/receipt", stamp["pair"])
        guesses = checked(snips.ROOT / "pair/proposals", rec["proposals"])["votes"]
        snips.inventory()
        docs, labels, queries, _ = snips.data()
        voter = UnanimousReview(docs, labels)
        index = FieldSearch(docs)
        for i, (query, proposal) in enumerate(zip(queries, guesses, strict=True)):
            yield voter, index.search(query, limit=16), i, proposal[0]
    else:
        rows = checked(hint.FILE, read(HERE / "results/hint.json")["file"])["results"][
            "team"
        ][name]
        part = hint.build.inventory()[name]
        train = hint.build.column(name, "passage", "label")
        require(set(part["query"]) == set(rows), "HINT3")
        voter = UnanimousReview(
            list(part["passage"].values()), [train[k] for k in part["passage"]]
        )
        for q in part["query"]:
            r = rows[q]
            yield voter, r["lex"], q, r["labels"]["pair.unanimous"]


async def run_group(s, name):
    start = time.monotonic()
    scopes = {}
    receipts = []
    for i, (voter, lex, q, prior) in enumerate(calls(name)):
        if voter not in scopes:
            scopes[voter] = seal([voter.keys, voter.labels])
        key = seal([name, scopes[voter], q])
        skip, row = await gate.check(s, voter, lex, key, i in (0, SIZES[name] - 1))
        receipts.append(
            {"proposed": prior is not None, "skip": skip, "scope": key, **row}
        )
    require(len(receipts) == SIZES[name], "Cases")
    save(ROOT / name, {"rows": receipts, "seconds": time.monotonic() - start})


async def lane(names):
    with bitext.store([]):
        async with server() as (s, _):
            require(
                "rerank" in (await call(s, "capabilities", {}))["contracts"],
                "Discovery",
            )
            for name in names:
                await run_group(s, name)


def worker(names):
    asyncio.run(lane(names))


def execute():
    start = time.monotonic()
    config = plan()
    require(config == read(PLAN), "Plan")
    ROOT.mkdir(mode=0o700)
    groups = sorted(SIZES, key=SIZES.get, reverse=True)
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(pool.map(worker, [groups[i::JOBS] for i in range(JOBS)]))
    elapsed = time.monotonic() - start
    require(elapsed <= config["seconds"] and plan() == config, "Budget or drift")
    save(
        ROOT / "seal",
        {
            "plan": digest(PLAN),
            "seconds": elapsed,
            "hashes": {name: digest(ROOT / name) for name in SIZES},
        },
    )


def report():
    stamp = read(ROOT / "seal")
    require(
        plan() == read(PLAN)
        and stamp["plan"] == digest(PLAN)
        and 0 < stamp["seconds"] <= 1200,
        "Seal",
    )
    results = {}
    for name, n in SIZES.items():
        data = checked(ROOT / name, stamp["hashes"][name])
        rows = data["rows"]
        require(
            len(rows) == len({r["scope"] for r in rows}) == n
            and all(
                1 <= r["bound"] <= 8
                and r["skip"] is (r["bound"] < 8)
                and type(r["proposed"]) is bool
                and len(r["trace"]) == 64
                and 0 < r["seconds"] <= 60
                for r in rows
            )
            and sum(r["seconds"] for r in rows) <= data["seconds"] <= stamp["seconds"],
            "Control",
        )
        results[name] = {
            "n": n,
            "proposals": sum(r["proposed"] for r in rows),
            "skipped": sum(r["skip"] for r in rows),
            "false_skips": sum(r["skip"] and r["proposed"] for r in rows),
            "seconds": data["seconds"],
            "bounds": dict(Counter(r["bound"] for r in rows)),
        }
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "seal"),
        "seconds": stamp["seconds"],
        "populations": results,
        "passed": not any(r["false_skips"] for r in results.values()),
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        save(PLAN, plan())
    elif sys.argv[1:] == ["--run"]:
        execute()
    elif not sys.argv[1:]:
        print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
    else:
        raise SystemExit(2)
