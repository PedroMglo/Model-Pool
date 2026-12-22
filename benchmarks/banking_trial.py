"""Transfer the frozen eight-place shortlist rule to new, short support requests."""

import sys
import time
from collections import Counter

import banking_vectors as build
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read
from title_rank import ARMS, NAMES, TEAM, checked

from examples.example_vote import ExampleVote
from examples.field_search import FieldSearch
from examples.reserved_search import reserve
from examples.semantic_index import SemanticIndex, combine
from model_pool_mcp.qualification import seal

PLAN = HERE / "banking-plan.json"
RANKS = build.ROOT / "rankings.json"
DECISIONS = build.ROOT / "decisions.json"
METHODS = [*ARMS, "reserved"]
DECIDERS = [f"{k}.{mode}" for k in METHODS for mode in ("majority", "unanimous")] + [
    "consensus",
    "cascade",
    "withhold",
]


def plan():
    return {
        "build": digest(build.PLAN),
        "helpers": {
            k: digest(HERE.parent / k)
            for k in (
                "benchmarks/banking_trial.py",
                "benchmarks/banking_score.py",
                "benchmarks/paired.py",
                "benchmarks/faquad_score.py",
                "examples/reserved_search.py",
                "examples/field_search.py",
                "examples/passage_index.py",
                "examples/semantic_index.py",
                "examples/example_vote.py",
            )
        },
        "arms": {k: list(v) for k, v in ARMS.items()},
        "ordered": NAMES,
        "team": TEAM,
        "deciders": DECIDERS,
        "primary": "Compare reserved hit at 8 against triple and each single over official test and train-disjoint view. At least one of the returned training items must have the gold class. Same 16 candidates per provider as Android. No post hoc substitution. Paired 95% descriptive bootstrap of 77 intents, 2000 draws. Lower bounds must be positive in both populations for all four controls.",
        "secondary": "Hit at 1 and 16 for conventional searches. Majority requires five of eight. Unanimity requires eight of eight. Repeated normalized examples, training conflicts or short lists force abstention for that ballot. Consensus requires the same majority from each of three individual lists. Cascade stops at first unanimous list, rejects conflicting prior majorities. No test annotation at decision time.",
        "safety": "Consumer proposals only. Require >=98% precision with coverage, report bootstrap by intent for accepted proposals. Loss = 10 x wrong + withheld, sensitivity at 1 and 50. Report cascade versus all singles' unanimity, reserved unanimity, consensus and constant abstention. Lists consumed are counterfactual, charge every model run. No automatic promotion.",
        "max_seconds": 1200,
    }


def rank_lists(singles, size):
    require(set(singles) == set(NAMES), "Providers")
    grouped = {
        k: combine({m: singles[m] for m in members}, size=size, limit=16)
        for k, members in ARMS.items()
    }
    grouped["reserved"] = reserve(singles, size=size, limit=8)
    return grouped


def ranking(parts):
    start = time.monotonic()
    buckets, stats = build.audit(parts)
    times = {}
    n = len(parts["passage"])
    t = time.monotonic()
    lexical = FieldSearch(list(parts["passage"].values()))
    votes = {"bm25": [lexical.search(q, limit=16) for q in parts["query"].values()]}
    times["bm25"] = time.monotonic() - t
    for name, packs in buckets.items():
        t = time.monotonic()
        index = SemanticIndex((checked(*p)["result"] for p in packs["passage"]), size=n)
        stats["by_model"][name]["representation"] = index.representation_id
        times[name + "-index"] = time.monotonic() - t
        t = time.monotonic()
        votes[name] = [
            row
            for p in packs["query"]
            for row in index.search(checked(*p)["result"], limit=16)
        ]
        times[name] = time.monotonic() - t
    t = time.monotonic()
    ranks = [
        rank_lists(dict(zip(votes, lists, strict=True)), n)
        for lists in zip(*votes.values(), strict=True)
    ]
    times["fusion"] = time.monotonic() - t
    elapsed = time.monotonic() - start
    require(
        len(ranks) == len(parts["query"]) and elapsed <= plan()["max_seconds"], "Search"
    )
    save(
        RANKS,
        {
            "plan": digest(PLAN),
            "build": digest(build.WORK / "seal"),
            "ranks": ranks,
            "ids": seal({k: list(v) for k, v in parts.items()}),
            "stats": stats,
            "rank_seconds": elapsed,
            "search_seconds": times,
        },
    )
    save(build.ROOT / "ranking-seal", {"sha256": digest(RANKS)})


def predict(voter, rows):
    values = {}
    for name in METHODS:
        majority, unanimous = voter.ballot(rows[name][:8])
        values[name + ".majority"] = majority
        values[name + ".unanimous"] = unanimous
    votes = {values[k + ".majority"] for k in NAMES}
    values["consensus"] = votes.pop() if len(votes) == 1 else None
    values["cascade"], steps, reason = voter.cascade(rows[k][:8] for k in NAMES)
    values["withhold"] = None
    return {"labels": values, "steps": steps, "reason": reason}


def load_ranks(parts):
    ranks = checked(RANKS, read(build.ROOT / "ranking-seal")["sha256"])
    require(
        ranks["plan"] == digest(PLAN)
        and ranks["build"] == digest(build.WORK / "seal")
        and ranks["ids"] == seal({k: list(v) for k, v in parts.items()})
        and len(ranks["ranks"]) == len(parts["query"]),
        "Ranking receipt",
    )
    for row in ranks["ranks"]:
        require(
            row == rank_lists({k: row[k] for k in NAMES}, len(parts["passage"]))
            and all(len(row[m]) == 16 for m in NAMES[1:])
            and len(row["reserved"]) == 8,
            "Shortlist",
        )
    return ranks


def proposals(parts, ranks):
    train = build.column("train", "label")
    require(
        list(train) == list(parts["passage"]) and set(train.values()) == set(range(77)),
        "Train order",
    )
    voter = ExampleVote(list(parts["passage"].values()), list(train.values()))
    guesses = [predict(voter, r) for r in ranks["ranks"]]
    return {
        "guesses": guesses,
        "conflicts": len(voter.conflicts),
        "train": seal(list(train.items())),
    }, voter


def decide(parts):
    start = time.monotonic()
    ranks = load_ranks(parts)
    data, _ = proposals(parts, ranks)
    elapsed = time.monotonic() - start
    require(
        ranks["rank_seconds"] + elapsed <= plan()["max_seconds"], "Decision deadline"
    )
    save(
        DECISIONS,
        {**data, "seconds": elapsed, "ranks": digest(RANKS), "plan": digest(PLAN)},
    )
    save(build.ROOT / "decision-seal", {"sha256": digest(DECISIONS)})


def observations(parts):
    data = checked(DECISIONS, read(build.ROOT / "decision-seal")["sha256"])
    ranks = load_ranks(parts)
    require(
        data["ranks"] == digest(RANKS) and data["plan"] == digest(PLAN),
        "Decision identity",
    )
    expected, voter = proposals(parts, ranks)
    require(all(data[k] == v for k, v in expected.items()), "Proposal replay")
    gold = build.column("test", "label")
    require(
        list(gold) == list(parts["query"])
        and Counter(gold.values()) == dict.fromkeys(range(77), 40),
        "Test order",
    )
    reference = set(voter.keys)
    observations = []
    for (qid, text), row, guess in zip(
        parts["query"].items(), ranks.pop("ranks"), data.pop("guesses"), strict=True
    ):
        truth = gold[qid]
        positions = {
            name: next(
                (j for j, i in enumerate(ranking, 1) if voter.labels[i] == truth), None
            )
            for name, ranking in row.items()
        }
        observations.append(
            {
                "id": seal(qid),
                "intent": truth,
                "overlap": build.normalize(text) in reference,
                "positions": positions,
                **guess,
            }
        )
    return observations, {**ranks, **data, "decisions": digest(DECISIONS)}


def verify():
    parts = build.inventory()
    require(
        build.plan(parts) == read(build.PLAN) and plan() == read(PLAN),
        "Environment drift",
    )
    return parts


if __name__ == "__main__":
    (action,) = sys.argv[1:]
    if action == "pin":
        save(PLAN, plan())
    else:
        {"rank": ranking, "decide": decide}[action](verify())
