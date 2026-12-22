"""Freeze both support catalogues before requesting any test targets."""

import sys
import time
from collections import Counter

import banking_trial as trial
import clinc_vectors as build
from banking_missing import filter_batches
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read
from title_rank import NAMES, TEAM, checked

from examples.example_vote import ExampleVote
from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex
from model_pool_mcp.qualification import seal

PLAN = HERE / "clinc-plan.json"
FILE = build.ROOT / "proposals.json"
STAMP = build.ROOT / "proposal-seal"
ARMS = {"known": 15000, "plus": 15250}
PRIMARY = "reserved.unanimous"
SINGLES = [k + ".unanimous" for k in NAMES]
CONTROLS = [
    *SINGLES,
    TEAM + ".unanimous",
    "bm25-paraphrase-minilm.unanimous",
    "consensus",
    "cascade",
]


def plan():
    require(trial.plan() == read(trial.PLAN), "Changed rules")
    return {
        "build": digest(build.PLAN),
        "previous": digest(trial.PLAN),
        "helpers": {
            k: digest(HERE / k)
            for k in ("clinc_trial.py", "clinc_score.py", "banking_missing.py")
        },
        "arms": ARMS,
        "deciders": trial.DECIDERS,
        "controls": CONTROLS,
        "primary": PRIMARY,
        "max_seconds": 1200,
        "procedure": "Run all 19 fixed ballots twice. Main known arm excludes outside examples. Plus includes them and maps a final outside vote to abstention. Same training conflict and duplicate checks. No change to weights. Seal both before opening test targets.",
        "evaluation": "Follow vector plan. Report costs 1,10,50 and paired loss reductions at 10 with descriptive 95% bootstrap, 2000 draws over true intentions. All outside requests form one cluster. Repeat excluding both overlaps with full train. Only flag replication for main if pooled precision >=98%, fewer unsupported errors than cascade and strictly positive lower bounds against a nonempty set of all qualifying unanimous singles on both views. No automatic promotion.",
    }


def verify():
    parts = build.inventory()
    require(plan() == read(PLAN) and build.plan(parts) == read(build.PLAN), "Drift")
    return parts


def targets(parts, split):
    train = split == "train"
    rows = build.column(split, "intent")
    expected = dict.fromkeys(range(151), 100 if train else 30)
    expected[build.OUTSIDE] = 250 if train else 1000
    require(
        list(rows) == list(parts["passage" if train else "query"])
        and Counter(rows.values()) == expected,
        "Population",
    )
    return rows


def ballot(voter, ranks):
    proposal = trial.predict(voter, ranks)
    return {
        "labels": {
            k: None if v == build.OUTSIDE else v for k, v in proposal["labels"].items()
        },
        "top": {k: [voter.labels[i] for i in rank[:8]] for k, rank in ranks.items()},
    }


def run_arm(parts, buckets, train, arm):
    keep = [arm == "plus" or label != build.OUTSIDE for label in train.values()]
    texts = [v for v, ok in zip(parts["passage"].values(), keep, strict=True) if ok]
    voter = ExampleVote(
        texts, [v for v, ok in zip(train.values(), keep, strict=True) if ok]
    )
    require(len(texts) == ARMS[arm], "Catalogue")
    lexical = FieldSearch(texts)
    votes = {"bm25": [lexical.search(q, limit=16) for q in parts["query"].values()]}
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
        guesses.append(ballot(voter, ranks))
    require(len(guesses) == len(parts["query"]), "Queries")
    return {
        "partition": seal(keep),
        "conflicts": len(voter.conflicts),
        "guesses": guesses,
    }


def generate(parts):
    start = time.monotonic()
    buckets, stats = build.audit(parts)
    train = targets(parts, "train")
    arms = {arm: run_arm(parts, buckets, train, arm) for arm in ARMS}
    elapsed = time.monotonic() - start
    require(elapsed <= plan()["max_seconds"], "Deadline")
    save(
        FILE,
        {
            "arms": arms,
            "stats": stats,
            "seconds": elapsed,
            "plan": digest(PLAN),
            "build": digest(build.WORK / "seal"),
            "queries": seal(list(parts["query"])),
            "train": seal(list(train.items())),
        },
    )
    save(STAMP, {"sha256": digest(FILE)})


def load(parts):
    data = checked(FILE, read(STAMP)["sha256"])
    train = targets(parts, "train")
    require(
        data["plan"] == digest(PLAN)
        and data["build"] == digest(build.WORK / "seal")
        and data["train"] == seal(list(train.items()))
        and data["queries"] == seal(list(parts["query"]))
        and set(data["arms"]) == set(ARMS),
        "Identity",
    )
    valid = set(range(151)) - {build.OUTSIDE}
    for arm, pack in data["arms"].items():
        allowed = valid | ({build.OUTSIDE} if arm == "plus" else set())
        require(
            pack["partition"]
            == seal([arm == "plus" or k != build.OUTSIDE for k in train.values()])
            and len(pack["guesses"]) == len(parts["query"]),
            "Membership",
        )
        for r in pack["guesses"]:
            require(
                set(r["labels"]) == set(trial.DECIDERS)
                and set(r["labels"].values()) <= valid | {None}
                and set(r["top"]) == set(trial.METHODS)
                and all(len(v) <= 8 and set(v) <= allowed for v in r["top"].values()),
                "Proposal",
            )
    return data


if __name__ == "__main__":
    (action,) = sys.argv[1:]
    if action == "pin":
        save(PLAN, plan())
    else:
        require(action == "run", "Action")
        generate(verify())
