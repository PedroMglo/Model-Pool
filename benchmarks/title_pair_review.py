"""Post-selection diagnostic only. Compare the reserved encoder pair on both title sites."""

import sys

import math_rank as trial
import paired
import title_rank as prior
from check import HERE, digest, require
from cqa_score import clusters, judgments
from horizon_trial import save
from squad_context import read

from model_pool_mcp.qualification import seal

ORDINARY = "-".join(trial.NAMES[1:])
PAIR = "reserved-" + ORDINARY
REPORT = HERE / "results/title-pair-review.json"


def review(source, receipt, path):
    data = read(receipt)
    parts = source.inventory()
    docs = list(parts["passage"])
    if source is trial.build:
        require(
            digest(trial.STAMP) == data["rank_seal"] and digest(path) == data["qrels"],
            "Mathematica source",
        )
        pack = trial.checked(trial.RANKS, read(trial.STAMP)["sha256"])
        require(
            read(source.PLAN)["ids"] == {k: seal(list(v)) for k, v in parts.items()},
            "Site order",
        )
        known = data["hits"]
    else:
        require(
            digest(path) == source.FILES["qrels/android/test.tsv"], "Android source"
        )
        pack = prior.checked(prior.RANKS, data["rank_seal"])
        require(
            pack["ids"] == seal({k: list(v) for k, v in parts.items()}), "Android order"
        )
        known = data["cuts"]["8"]["hits"]
    labels = judgments(path, set(parts["query"]), set(docs))
    groups = clusters(labels)
    hits = {k: set() for k in [*trial.NAMES, ORDINARY, trial.TEAM, trial.TARGET, PAIR]}
    changes = 0
    for q, row in zip(parts["query"], pack["ranks"], strict=True):
        ranks = trial.shortlist({m: row[m] for m in trial.NAMES}, len(docs))
        require(all(ranks[k] == v for k, v in row.items()), "Changed votes")
        for key, bucket in hits.items():
            if labels[q].intersection(docs[i] for i in ranks[key][:8]):
                bucket.add(q)
        changes += set(ranks[PAIR]) != set(ranks[ORDINARY][:8])
    require(
        all(len(s) == known[k] for k, s in hits.items() if k in known),
        "Previous scores",
    )
    union = hits[trial.NAMES[1]] | hits[trial.NAMES[2]]
    return {
        "source": digest(receipt),
        "queries": len(labels),
        "units": len(set(groups.values())),
        "hits": {k: len(v) for k, v in hits.items()},
        "changed_by_reserve": changes,
        "any_encoder": len(union),
        "lost_by_pair": len(union - hits[PAIR]),
        "only_pair": len(hits[PAIR] - union),
        "versus": {
            m: paired.paired(
                [
                    (groups[q], int(q in other), int(q in hits[PAIR]))
                    for q in parts["query"]
                ]
            )
            for m, other in hits.items()
            if m != PAIR
        },
    }


def report():
    return {
        "adapter": digest(HERE / "title_pair_review.py"),
        "method": PAIR,
        "mathematica": review(
            trial.build, trial.RESULT, trial.ROOT / "qrels/mathematica/test.tsv"
        ),
        "android": review(
            trial.base,
            HERE / "results/title-index.json",
            trial.base.ROOT / "qrels/android/test.tsv",
        ),
        "scope": "Post hoc. The pair was selected after observing all scores. Within-site comparisons only. No new model calls, no independent replication, no adjustment for multiple comparisons.",
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        require(report() == read(REPORT), "Pair review")
    elif sys.argv[1:] == ["score"]:
        save(REPORT, report())
    else:
        raise SystemExit("Expected score or check")
