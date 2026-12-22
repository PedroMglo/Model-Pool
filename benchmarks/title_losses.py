"""Post-hoc shortlist loss diagnostic on the frozen Android title rankings."""

import json
import sys
import time
from collections import Counter

import paired
import title_rank as rank
import title_vectors as build
from check import HERE, digest, require
from cqa_score import clusters, judgments
from horizon_trial import save
from squad_context import read

from examples.reserved_search import reserve

PLAN = HERE / "title-losses-plan.json"
SOURCE = HERE / "results/title-index.json"


def pin():
    require(
        rank.plan() == read(rank.PLAN) and digest(rank.PLAN) == read(SOURCE)["plan"],
        "Previous plans",
    )
    return {
        "previous": digest(SOURCE),
        "adapter": digest(HERE / "title_losses.py"),
        "consumer": digest(HERE.parent / "examples/reserved_search.py"),
        "purpose": "Retrospective diagnostic only. Attribute the 74 lost lists to rank, support and cutoff. No new inference or selection of defaults.",
        "rule": "Protect first two per supplier (floor(8/3)), deduplicate, fill from existing RRF, retain eight positions. Compare with triple and MiniLM using identical queries. Preserve IDs and query order.",
        "max_seconds": 120,
        "promotion": False,
    }


def diagnose(ballots, truth):
    singles = {m: ballots[m] for m in rank.NAMES}
    relevant = {i for row in singles.values() for i in row[:8] if i in truth}
    if not relevant or truth.intersection(ballots[rank.TEAM][:8]):
        return None
    best = min(
        row.index(i) + 1 for row in singles.values() for i in relevant if i in row
    )
    return {
        "best_position": str(best),
        "max_support_16": str(
            max(sum(i in row for row in singles.values()) for i in relevant)
        ),
        "only_provider_8": "+".join(
            m for m, row in singles.items() if truth.intersection(row[:8])
        ),
        "later_match": "9-16"
        if truth.intersection(ballots[rank.TEAM][8:])
        else "absent",
    }


def report():
    start = time.monotonic()
    prior = read(SOURCE)
    parts = build.inventory()
    rows = rank.checked(rank.RANKS, prior["rank_seal"])
    docs = list(parts["passage"])
    require(
        rows["ids"] == build.seal({k: list(v) for k, v in parts.items()}),
        "Source order",
    )
    ranks = dict(zip(parts["query"], rows["ranks"], strict=True))
    proposed = {
        q: reserve({k: r[k] for k in rank.NAMES}, size=len(docs))
        for q, r in ranks.items()
    }
    for q, r in ranks.items():
        require(
            len(set(proposed[q])) == len(proposed[q]) == 8
            and all(set(r[k][:2]) <= set(proposed[q]) for k in rank.NAMES),
            "Reservation",
        )
    t = time.monotonic() - start
    require(t <= read(PLAN)["max_seconds"], "Deadline")
    path = "qrels/android/test.tsv"
    require(digest(build.ROOT / path) == build.FILES[path], "Labels")
    labels = judgments(build.ROOT / path, set(ranks), set(docs))
    groups = clusters(labels)
    positions = {d: i for i, d in enumerate(docs)}
    counts = {}
    outcomes = {k: [] for k in (rank.TEAM, build.NAMES[1])}
    gained = 0
    for q, r in ranks.items():
        truth = {positions[d] for d in labels[q]}
        hit = bool(truth.intersection(proposed[q]))
        detail = diagnose(r, truth)
        if detail:
            gained += hit
            for key, value in detail.items():
                counts.setdefault(key, Counter())[value] += 1
        for key, pairs in outcomes.items():
            pairs.append(
                (groups[q], int(bool(truth.intersection(r[key][:8]))), int(hit))
            )
    old = prior["cuts"]["8"]
    require(
        all(sum(c.values()) == old["lost_by_team"] for c in counts.values())
        and all(sum(x[1] for x in v) == old["hits"][k] for k, v in outcomes.items()),
        "Reconciliation",
    )
    return {
        "plan": digest(PLAN),
        "promotion": False,
        "queries": len(ranks),
        "losses": counts,
        "protected_hits": sum(x[2] for x in outcomes[rank.TEAM]),
        "recovered_from_lost": gained,
        "versus": {k: paired.paired(v) for k, v in outcomes.items()},
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin())
    else:
        require(sys.argv[1:] == ["score"] and read(PLAN) == pin(), "Pin")
        print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
