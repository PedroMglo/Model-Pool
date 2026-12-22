"""Independently verify positions, hits, intervals and batch costs from private files."""

import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "artifacts/benchmarks/v1/nanoquora"


def check(ok):
    if not ok:
        raise ValueError("Independent NanoQuora recount failed")


def table(role, fields):
    path = ROOT / "data" / role / "train-00000-of-00001.parquet"
    pin = json.loads((HERE / "nano-build-plan.json").read_text())
    check(hashlib.sha256(path.read_bytes()).hexdigest() == pin["files"][role])
    return pq.read_table(path, columns=fields).to_pylist()


def ids(role):
    return sorted(
        [row["_id"] for row in table(role, ["_id"])],
        key=lambda k: hashlib.sha256(json.dumps(k).encode()).digest(),
    )


def audit_cost(stats, models):
    parts = ROOT / "vectors"
    hashes = json.loads((parts / "seal").read_text())["hashes"]
    check(len(hashes) == 160)
    elapsed = defaultdict(list)
    for i, sha in enumerate(hashes):
        content = (parts / f"{i}.json").read_bytes()
        check(hashlib.sha256(content).hexdigest() == sha)
        row = json.loads(content)
        counts = row["costs"]
        check(len(counts["single"]) == 4 and len(counts["grouped"]) == 1)
        check(
            sum(c["steps"] for c in counts["single"])
            == counts["grouped"][0]["steps"]
            == 4
        )
        for k in ("single", "grouped"):
            elapsed[models[i % 2], k].extend(c["seconds"] for c in counts[k])
    for name in models:
        measured = stats["by_model"][name]
        for k in ("single", "grouped"):
            check(math.fsum(elapsed[name, k]) == measured[k]["seconds"])
        check(
            measured["reduction"]
            == 1 - measured["grouped"]["seconds"] / measured["single"]["seconds"]
        )


def recount():
    # The independent implementation uses only the standard library and PyArrow.
    sys.path.insert(0, str(HERE))
    import gaming_recount as ref

    report = json.loads((HERE / "results/nanoquora.json").read_text())
    stamp = ROOT / "rank-seal"
    check(
        ref.sha(stamp) == report["rank_seal"]
        and ref.sha(ROOT / "ranks.json") == json.loads(stamp.read_text())["sha256"]
    )
    ranks = json.loads((ROOT / "ranks.json").read_text())["ranks"]
    docs, queries = ids("corpus"), ids("queries")
    check(
        len(docs) == len(set(docs)) == 5046 and len(queries) == len(set(queries)) == 50
    )
    labels = defaultdict(set)
    for row in table("qrels", ["query-id", "corpus-id"]):
        q, d = row["query-id"], row["corpus-id"]
        check(d in docs and d not in labels[q])
        labels[q].add(d)
    check(
        set(labels) == set(queries)
        and sum(map(len, labels.values())) == report["positives"] == 70
    )
    groups = list(ref.components(labels))
    check(len(groups) == report["units"] > 1)
    hits = {k: set() for k in ("bm25", *ref.MODELS, ref.PAIR, ref.CANDIDATE)}
    for q, row in zip(queries, ranks, strict=True):
        check(row.keys() == hits.keys() and all(len(row[m]) == 16 for m in ref.MODELS))
        for method, ballot in row.items():
            check(
                len(set(ballot)) == len(ballot) <= 16
                and all(type(i) is int and 0 <= i < len(docs) for i in ballot)
            )
            if labels[q].intersection(docs[i] for i in ballot[:8]):
                hits[method].add(q)
        plain, protected = ref.fused(*(row[m] for m in ref.MODELS))
        check(row[ref.PAIR] == plain and row[ref.CANDIDATE] == protected)
    new = hits[ref.CANDIDATE]
    for k, old in hits.items():
        check(len(old) == report["hits"][k])
        if k != ref.CANDIDATE:
            p = report["versus"][k]
            check(
                len(new - old) == p["improved"]
                and len(old - new) == p["worse"]
                and ref.interval(groups, new, old) == p["interval"]
            )
    audit_cost(report["stats"], ref.MODELS)
    print(
        "Verified",
        len(queries),
        "queries,",
        len(groups),
        "components and 160 paired blocks",
    )


if __name__ == "__main__":
    recount()
