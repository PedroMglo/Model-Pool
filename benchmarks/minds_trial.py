"""Cross-fit fixed catalogue rules. A query never contributes to its own index."""

import json
import sys
import time
from collections import Counter

import banking_trial as bank
import minds_vectors as build
import paired
from banking_missing import filter_batches
from banking_score import decisions
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read
from title_rank import NAMES, checked

from examples.example_vote import ExampleVote
from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex
from model_pool_mcp.qualification import seal

PLAN = HERE / "minds-plan.json"
FILE = build.ROOT / "proposals.json"
STAMP = build.ROOT / "proposal-seal"
PRIMARY = "reserved.unanimous"
PAIR = "bm25-e5-small.unanimous"
CONTROLS = [PAIR, *(k + ".unanimous" for k in NAMES)]
ARMS = ["closed", "open"]


def plan():
    require(bank.plan() == read(bank.PLAN), "Rules")
    return {
        "build": digest(build.PLAN),
        "prior": digest(bank.PLAN),
        "helpers": {
            k: digest(HERE / k) for k in ("minds_trial.py", "banking_missing.py")
        },
        "primary": PRIMARY,
        "controls": CONTROLS,
        "arms": ARMS,
        "deciders": bank.DECIDERS,
        "design": "Same nineteen proposals as BANKING77. Each fold uses only the other four, filtered by language. The open variant excludes the three classes pinned before labels. Held-out labels never enter voting. One column serves the five rotations. No model or parameter is fitted. Freeze all proposals before evaluation. No new inferences.",
        "evaluation": "Follow build hypothesis. Score every request, group loss differences by true intent including the three removed ones. Same views for closed catalogue retained as diagnostics, without a false rate when no unsupported requests exist. No speaker IDs or claims of speaker independence. Do not pool languages or count them as separate replications.",
    }


def verify():
    parts = build.inventory()
    require(build.plan(parts) == read(build.PLAN) and plan() == read(PLAN), "Drift")
    return parts


def folds(texts, locale, f):
    keys = [key for key in texts if key.startswith(locale + "/")]
    return (
        [i for i in keys if build.fold(texts[i]) != f],
        [i for i in keys if build.fold(texts[i]) == f],
    )


def population(texts):
    labels = build.column("intent_class")
    require(
        list(labels) == list(texts) and set(labels.values()) == set(range(14)), "Labels"
    )
    return labels


def one(texts, train, test, labels, buckets):
    # labels is restricted to training examples by the caller.
    require(list(labels) == train and set(train).isdisjoint(test), "Fold")
    docs = [texts[k] for k in train]
    voter = ExampleVote(docs, list(labels.values()))
    require(
        set(voter.keys).isdisjoint(build.base.normalize(texts[k]) for k in test),
        "Repeat",
    )
    targets = set(test)
    keep = [key in labels for key in texts]
    query = [key in targets for key in texts]
    lexical = FieldSearch(docs)
    votes = {"bm25": [lexical.search(texts[q], limit=16) for q in test]}
    for name, packs in buckets.items():
        dense = SemanticIndex(filter_batches(packs["passage"], keep), size=len(train))
        votes[name] = [
            r
            for batch in filter_batches(packs["query"], query)
            for r in dense.search(batch, limit=16)
        ]
    guesses = {}
    for q, *lists in zip(test, *(votes[m] for m in NAMES), strict=True):
        singles = dict(zip(NAMES, lists, strict=True))
        ranks = bank.rank_lists(singles, len(train))
        guesses[q] = {
            "singles": singles,
            "reserved": ranks["reserved"],
            "pair": ranks["bm25-e5-small"][:8],
            "labels": bank.predict(voter, ranks)["labels"],
        }
    return {
        "index": seal(train),
        "size": len(train),
        "conflicts": len(voter.conflicts),
        "rows": guesses,
    }


def generate(parts):
    start = time.monotonic()
    buckets, stats = build.audit(parts)
    texts = parts["query"]
    labels = population(texts)
    results = {}
    for locale in build.SIZES:
        results[locale] = {}
        for f in range(5):
            support, test = folds(texts, locale, f)
            results[locale][str(f)] = {}
            for arm in ARMS:
                train = [
                    i
                    for i in support
                    if arm == "closed" or labels[i] not in build.withheld()
                ]
                results[locale][str(f)][arm] = one(
                    texts, train, test, {i: labels[i] for i in train}, buckets
                )
    elapsed = time.monotonic() - start
    require(elapsed <= 1200, "Deadline")
    save(
        FILE,
        {
            "results": results,
            "seconds": elapsed,
            "plan": digest(PLAN),
            "build": digest(build.WORK / "seal"),
            "stats": stats,
        },
    )
    save(STAMP, {"sha256": digest(FILE)})


def load():
    data = checked(FILE, read(STAMP)["sha256"])
    require(
        data["plan"] == digest(PLAN)
        and data["build"] == digest(build.WORK / "seal")
        and set(data["results"]) == set(build.SIZES),
        "Identity",
    )
    return data


def loss(row, key):
    value = row["labels"][key]
    if value is None:
        return int(row["supported"])
    return 0 if row["intent"] == value else 10


def measure(rows, name):
    known = [r for r in rows if r["supported"]]
    false = sum(not r["supported"] and r["labels"][name] is not None for r in rows)
    local = decisions(known, name)
    total = local["correct"] + local["wrong"] + false
    return {
        "supported": local,
        "unsupported_false": false,
        "unsupported_withheld": len(rows) - len(known) - false,
        "pooled_precision": local["correct"] / total if total else None,
        "pooled_coverage": total / len(rows),
        "cost": {p: v + int(p) * false for p, v in local["cost"].items()},
    }


def score_rows(rows):
    methods = {k: measure(rows, k) for k in bank.DECIDERS}
    savings = {
        k: paired.paired((r["intent"], -loss(r, k), -loss(r, PRIMARY)) for r in rows)
        for k in [*CONTROLS, "cascade", "consensus", "bm25-paraphrase-minilm.unanimous"]
    }
    eligible = sum(r["supported"] for r in rows)
    focal = methods[PRIMARY]
    return {
        "methods": methods,
        "savings": savings,
        "eligible": eligible,
        "unsupported": len(rows) - eligible,
        "signal": (focal["pooled_precision"] or 0) >= 0.98
        and focal["unsupported_false"] < methods["cascade"]["unsupported_false"]
        and all(savings[k]["interval"][0] > 0 for k in CONTROLS),
    }


def observations(parts, data, locale, arm):
    texts = parts["query"]
    labels = population(texts)
    rows = []
    counts = []
    for f in range(5):
        original, test = folds(texts, locale, f)
        train = [
            i for i in original if arm == "closed" or labels[i] not in build.withheld()
        ]
        record = data["results"][locale][str(f)][arm]
        require(
            record["index"] == seal(train)
            and record["size"] == len(train)
            and set(record["rows"]) == set(test),
            "Partition",
        )
        voter = ExampleVote([texts[i] for i in train], [labels[i] for i in train])
        require(len(set(voter.labels)) == (14 if arm == "closed" else 11), "Support")
        for q in test:
            proposed = record["rows"][q]
            rankings = bank.rank_lists(proposed["singles"], len(train))
            require(
                proposed["reserved"] == rankings["reserved"]
                and proposed["pair"] == rankings["bm25-e5-small"][:8]
                and proposed["labels"] == bank.predict(voter, rankings)["labels"],
                "Replay",
            )
            rows.append(
                {
                    "id": q,
                    "intent": labels[q],
                    "supported": labels[q] in voter.labels,
                    "labels": proposed["labels"],
                }
            )
        counts.append([len(train), len(test)])
    require(
        len({r["id"] for r in rows}) == len(rows) == build.SIZES[locale], "Completeness"
    )
    return {
        **score_rows(rows),
        "folds": counts,
        "classes": Counter(str(r["intent"]) for r in rows),
    }


def report():
    parts = verify()
    data = load()
    views = {
        lang: {arm: observations(parts, data, lang, arm) for arm in ARMS}
        for lang in build.SIZES
    }
    data.pop("results")
    return {
        **data,
        "proposals": digest(FILE),
        "views": views,
        "repeat": all(v["open"]["signal"] for v in views.values()),
        "promotion": False,
    }


if __name__ == "__main__":
    (action,) = sys.argv[1:]
    if action == "pin":
        save(PLAN, plan())
    elif action == "run":
        generate(verify())
    else:
        require(action == "score", "Action")
        print(json.dumps(report(), allow_nan=False, sort_keys=True, indent=2))
