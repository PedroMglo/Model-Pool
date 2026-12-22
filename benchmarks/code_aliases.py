"""Retrospective bounds and ambiguity on sealed DLTrans ID rankings."""

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

from check import HERE, LOCK, digest, require
from code_corpus import INDEX, load
from code_transfer import WORK, corpus_ids
from code_transfer_score import METHODS

SOURCE = HERE / "results/r04-dl.json"


def discount(rank):
    return 1 / math.log2(1 + rank) if rank <= 10 else 0


def text_score(ranking, target, docs):
    """Expected official score if interchangeable candidates permute uniformly."""
    positions = [i for i, j in enumerate(ranking, 1) if docs[j] == docs[target]]
    require(positions, "Missing target")
    return fmean(map(discount, positions))


def upper(groups):
    """Oracle bound when one fixed ID ranking must serve every identical query."""
    total = sum(len(v) for v in groups.values())
    require(total > 0, "Empty groups")
    return (
        sum(
            n * discount(i)
            for v in groups.values()
            for i, (_, n) in enumerate(Counter(v).most_common(), 1)
        )
        / total
    )


def run():
    report = json.loads(SOURCE.read_text())
    pin = report["receipt"]
    require(pin["inventory"] == digest(INDEX) and pin["protocol"] == LOCK, "Inputs")
    path = WORK / "seal.json"
    require(digest(path) == report["sealed"], "Seal")
    files = json.loads(path.read_text())
    require(all(digest(WORK / k) == v for k, v in files.items()), "Files")
    corpus = load("corpus")
    ids = corpus_ids(corpus)
    docs = [corpus[k] for k in ids]
    queries = load("queries")
    targets = {r["query-id"]: ids.index(r["corpus-id"]) for r in load("labels")}
    groups = defaultdict(list)
    unique = defaultdict(lambda: defaultdict(set))
    scores = defaultdict(list)
    observed = defaultdict(list)
    for i, (key, q) in enumerate(queries.items()):
        identity, ranks, _ = json.loads((WORK / f"rank-{i}.json").read_text())
        require(identity == key and ranks.keys() == set(METHODS), "Order")
        target = targets[key]
        groups[q].append(target)
        for name, ranking in ranks.items():
            unique[name][q].add(tuple(ranking[:10]))
            scores[name].append(text_score(ranking, target, docs))
            observed[name].append(discount(ranking.index(target) + 1))
    require(
        len(groups) == report["query_groups"]
        and all(
            abs(fmean(v) - report["methods"][k]["ndcg10"]) < 1e-12
            for k, v in observed.items()
        ),
        "Reconciliation",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "original": digest(SOURCE),
        "scope": "Post-hoc sensitivity. Expected ID nDCG@10 if each set of identical candidate texts is uniformly permuted in place. The oracle bound uses labels and applies only to rankings invariant to duplicate query IDs.",
        "query_groups": len(groups),
        "multiple_target_ids": sum(len(set(v)) > 1 for v in groups.values()),
        "multiple_target_texts": sum(
            len({docs[j] for j in v}) > 1 for v in groups.values()
        ),
        "id_oracle_bound": upper(groups),
        "permuted_ndcg10": {k: fmean(v) for k, v in scores.items()},
        "nonidentical_top10_groups": {
            k: sum(len(v) > 1 for v in g.values()) for k, g in unique.items()
        },
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
