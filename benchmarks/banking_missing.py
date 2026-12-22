"""Pre-registered transfer to a consumer missing 15 intent categories."""

import json
import sys
import time
from collections import Counter

import banking_trial as trial
import banking_vectors as build
from banking_score import decisions
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read
from title_rank import NAMES, checked

from examples.example_vote import ExampleVote
from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex
from model_pool_mcp.qualification import seal

PLAN = HERE / "banking-missing-plan.json"
FILE = build.ROOT / "missing.json"
STAMP = build.ROOT / "missing-seal"


def removed():
    return sorted(range(77), key=lambda i: seal(["banking77-missing", i]))[:15]


def plan():
    return {
        "original": digest(trial.PLAN),
        "adapter": digest(HERE / "banking_missing.py"),
        "removed": removed(),
        "max_seconds": 1200,
        "scope": "Counterfactual closed vs missing categories. Remove all training examples of the first 15 of 77 integer intent IDs by fixed hash. Keep every test request. Rebuild lexical and semantic rankings using the exact same sealed provider batches. No model calls or test labels before both sets of proposals are sealed.",
        "metrics": "By method: false proposals on unsupported requests, precision and coverage on supported requests, pooled precision over all proposals. Correct rejection is a withheld unsupported request. Separate unsupported false proposals and avoid rewarding their withholding as a prediction. No promotion.",
    }


def filter_batches(packs, keep):
    offset = 0
    for p in packs:
        result = checked(*p)["result"]
        vectors = result["vectors"]
        rows = [v for j, v in enumerate(vectors, offset) if keep[j]]
        offset += len(vectors)
        if rows:
            yield {**result, "vectors": rows}
    require(offset == len(keep), "Corpus size")


def generate(parts):
    start = time.monotonic()
    sealed = checked(trial.DECISIONS, read(build.ROOT / "decision-seal")["sha256"])
    require(sealed["plan"] == digest(trial.PLAN), "Full decisions")
    buckets, _ = build.audit(parts)
    train = build.column("train", "label")
    require(
        list(train) == list(parts["passage"])
        and seal(list(train.items())) == sealed["train"],
        "Training identity",
    )
    excluded = set(removed())
    keep = [k not in excluded for k in train.values()]
    texts = [v for v, ok in zip(parts["passage"].values(), keep, strict=True) if ok]
    voter = ExampleVote(texts, [k for k in train.values() if k not in excluded])
    require(set(voter.labels) == set(range(77)) - set(removed()), "Restricted catalog")
    index = FieldSearch(texts)
    votes = {"bm25": [index.search(q, limit=16) for q in parts["query"].values()]}
    for name, packs in buckets.items():
        dense = SemanticIndex(filter_batches(packs["passage"], keep), size=len(texts))
        votes[name] = [
            row
            for p in packs["query"]
            for row in dense.search(checked(*p)["result"], limit=16)
        ]
    guesses = []
    for lists in zip(*(votes[k] for k in NAMES), strict=True):
        ranks = trial.rank_lists(dict(zip(NAMES, lists, strict=True)), len(texts))
        guesses.append(trial.predict(voter, ranks))
    elapsed = time.monotonic() - start
    require(
        elapsed <= plan()["max_seconds"] and len(guesses) == len(parts["query"]),
        "Deadline or population",
    )
    save(
        FILE,
        {
            "plan": digest(PLAN),
            "full": digest(trial.DECISIONS),
            "index_size": len(texts),
            "partition": seal(keep),
            "queries": seal(list(parts["query"])),
            "seconds": elapsed,
            "guesses": guesses,
        },
    )
    save(STAMP, {"sha256": digest(FILE)})


def report(parts):
    data = checked(FILE, read(STAMP)["sha256"])
    require(
        data["plan"] == digest(PLAN)
        and data["full"] == digest(trial.DECISIONS)
        and data["queries"] == seal(list(parts["query"])),
        "Identity",
    )
    rows, receipt = trial.observations(parts)
    lost = set(removed())
    seen, unseen = [], []
    for row, guess in zip(rows, data.pop("guesses"), strict=True):
        require(
            set(guess["labels"]) == set(trial.DECIDERS)
            and not lost.intersection(guess["labels"].values()),
            "Missing category proposed",
        )
        target = unseen if row["intent"] in lost else seen
        target.append(
            {
                "intent": row["intent"],
                "labels": guess["labels"],
                "original": row["labels"],
            }
        )
    require(
        len(seen) == 2480
        and len(unseen) == 600
        and receipt["decisions"] == data["full"],
        "Population",
    )
    methods = {}
    for name in trial.DECIDERS:
        supported = decisions(seen, name)
        false = sum(r["labels"][name] is not None for r in unseen)
        outcomes = Counter(
            "withheld"
            if r["labels"][name] is None
            else "same"
            if r["labels"][name] == r["original"][name]
            else "changed"
            for r in seen
        )
        total = supported["wrong"] + supported["correct"] + false
        methods[name] = {
            "supported": supported,
            "unsupported_false": false,
            "unsupported_withheld": len(unseen) - false,
            "pooled_precision": supported["correct"] / total if total else None,
            "pooled_coverage": total / len(rows),
            "supported_changes": outcomes,
        }
    return {
        **data,
        "methods": methods,
        "eligible": len(seen),
        "unsupported": len(unseen),
        "promotion": False,
        "seal": digest(FILE),
    }


if __name__ == "__main__":
    (action,) = sys.argv[1:]
    if action == "pin":
        save(PLAN, plan())
    else:
        require(plan() == read(PLAN), "Preregistration")
        parts = trial.verify()
        if action == "run":
            generate(parts)
        else:
            require(action == "score", "run or score")
            print(json.dumps(report(parts), sort_keys=True, allow_nan=False, indent=2))
