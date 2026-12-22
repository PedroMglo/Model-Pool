"""Reconstruct the two ordered lists, counts and intervals without MCP or scorer."""

import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "artifacts/benchmarks/v1/cqa-gaming"
MODELS = ("e5-small", "paraphrase-minilm")
PAIR = "-".join(MODELS)
CANDIDATE = "reserved-" + PAIR


def check(ok):
    if not ok:
        raise ValueError("Independent Gaming recount failed")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ids(role):
    path = ROOT / "corpus/gaming" / role / f"{role}-00000-of-00001.parquet"
    keys = pq.read_table(path, columns=["_id"])["_id"].to_pylist()
    return sorted(
        keys, key=lambda key: hashlib.sha256(json.dumps(key).encode()).digest()
    )


def fused(left, right):
    rank = {
        i: [votes.index(i) + 1 for votes in (left, right) if i in votes]
        for i in set(left + right)
    }

    def key(i):
        return (-sum(1 / (60 + n) for n in rank[i]), min(rank[i]), i)

    order = sorted(rank, key=key)
    fixed = set(left[:4] + right[:4])
    others = [i for i in order if i not in fixed]
    selected = fixed.union(others[: 8 - len(fixed)])
    prefix = [i for i in order[:8] if i in selected]
    suffix = sorted(selected.difference(prefix), key=lambda i: (min(rank[i]), i))
    return order[:16], prefix + suffix


def components(labels):
    """Traverse the bipartite graph starting at the smallest unseen query."""
    reverse = defaultdict(set)
    for q, docs in labels.items():
        for d in docs:
            reverse[d].add(q)
    unseen = set(labels)
    for first in sorted(labels):
        if first not in unseen:
            continue
        group = set()
        todo = {first}
        while todo:
            q = todo.pop()
            group.add(q)
            unseen.remove(q)
            for d in labels[q]:
                todo.update(reverse[d] & unseen)
        yield group


def interval(groups, new, old):
    n = len(groups)
    rng = random.Random(20261218)
    values = [(len(g & new) - len(g & old), len(g)) for g in groups]
    samples = []
    for _ in range(2000):
        diffs, sizes = zip(
            *(values[int(rng.random() * n)] for _ in range(n)), strict=True
        )
        samples.append(sum(diffs) / sum(sizes))
    samples.sort()
    return [samples[49], samples[1949]]


def recount():
    report = json.loads((HERE / "results/gaming-titles.json").read_text())
    stamp = ROOT / "rank-seal"
    check(
        sha(stamp) == report["rank_seal"]
        and sha(ROOT / "ranks.json") == json.loads(stamp.read_text())["sha256"]
    )
    ranks = json.loads((ROOT / "ranks.json").read_text())["ranks"]
    docs = ids("corpus")
    queries = ids("queries")
    check(
        len(docs) == len(set(docs)) == 45301
        and len(queries) == len(set(queries)) == 1595
    )
    docset = set(docs)
    path = ROOT / "qrels/gaming/test.tsv"
    check(sha(path) == report["qrels"])
    labels = defaultdict(set)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for record in csv.DictReader(stream, delimiter="\t"):
            q, d = record["query-id"], record["corpus-id"]
            check(float(record["score"]) == 1 and d in docset and d not in labels[q])
            labels[q].add(d)
    check(
        set(labels) == set(queries)
        and sum(map(len, labels.values())) == report["positives"]
    )
    groups = list(components(labels))
    check(len(groups) == report["units"] > 1)
    hits = {k: set() for k in ("bm25", *MODELS, PAIR, CANDIDATE)}
    changes = 0
    for q, row in zip(queries, ranks, strict=True):
        check(row.keys() == hits.keys())
        for name, ballot in row.items():
            check(
                len(ballot) == len(set(ballot)) <= 16
                and all(type(i) is int and 0 <= i < len(docs) for i in ballot)
            )
            if labels[q].intersection(docs[i] for i in ballot[:8]):
                hits[name].add(q)
        check(all(len(row[m]) == 16 for m in MODELS))
        ordinary, protected = fused(*(row[m] for m in MODELS))
        check(row[PAIR] == ordinary and row[CANDIDATE] == protected)
        changes += set(ordinary[:8]) != set(protected)
    check(changes == report["changed_membership"])
    new = hits[CANDIDATE]
    for k, old in hits.items():
        check(len(old) == report["hits"][k])
        if k != CANDIDATE:
            p = report["versus"][k]
            check(
                len(new - old) == p["improved"]
                and len(old - new) == p["worse"]
                and interval(groups, new, old) == p["interval"]
            )
    encoders = hits[MODELS[0]] | hits[MODELS[1]]
    union = encoders | hits["bm25"]
    check(
        len(union) == report["any_single"]
        and len(new - union) == report["team_only"]
        and len(union - new) == report["lost_by_team"]
        and len(new - encoders) == report["beyond_encoders"]
        and len(encoders - new) == report["lost_from_encoders"]
    )
    print("Verified", len(queries), "queries and", len(groups), "components")


if __name__ == "__main__":
    recount()
