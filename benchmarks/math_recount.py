"""Independent recount of the protected triple from sealed singles and BEIR IDs.

Run with the isolated Parquet reader. No engine, index or scoring modules.
"""

import csv
import hashlib
import json
from pathlib import Path

import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "artifacts/benchmarks/v1/cqa-mathematica"


def check(ok):
    if not ok:
        raise ValueError("Independent title recount failed")


def ids(role):
    path = ROOT / "corpus/mathematica" / role / f"{role}-00000-of-00001.parquet"
    keys = pq.read_table(path, columns=["_id"])["_id"].to_pylist()
    return sorted(
        keys, key=lambda key: hashlib.sha256(json.dumps(key).encode()).digest()
    )


def recount():
    raw = (ROOT / "ranks.json").read_bytes()
    receipt = json.loads((HERE / "results/math-titles.json").read_text())
    stamp = (ROOT / "rank-seal").read_bytes()
    check(hashlib.sha256(stamp).hexdigest() == receipt["rank_seal"])
    check(hashlib.sha256(raw).hexdigest() == json.loads(stamp)["sha256"])
    ranks = json.loads(raw)["ranks"]
    docs = ids("corpus")
    queries = ids("queries")
    check(
        len(docs) == len(set(docs)) == 16705
        and len(queries) == len(set(queries)) == 804
    )
    path = ROOT / "qrels/mathematica/test.tsv"
    check(hashlib.sha256(path.read_bytes()).hexdigest() == receipt["qrels"])
    truth = set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for record in csv.DictReader(stream, delimiter="\t"):
            check(float(record["score"]) == 1)
            truth.add((record["query-id"], record["corpus-id"]))
    check(len(truth) == receipt["positives"] and {q for q, _ in truth} == set(queries))
    names = ["bm25", "e5-small", "paraphrase-minilm"]
    ordinary = "-".join(names)
    reserved = "reserved-" + ordinary
    methods = [*names, ordinary, reserved]
    hits = {k: set() for k in methods}
    for query, row in zip(queries, ranks, strict=True):
        votes = [row[m] for m in names]
        totals = {}
        leaders = set()
        for v in votes:
            check(len(v) == len(set(v)) <= 16)
            leaders.update(v[:2])
            for rank, d in enumerate(v, 1):
                check(type(d) is int and 0 <= d < len(docs))
                totals[d] = totals.get(d, 0) + 1 / (60 + rank)
        order = sorted(
            totals,
            key=lambda d: (-totals[d], min(v.index(d) for v in votes if d in v), d),
        )
        check(row[ordinary] == order[:16])
        rest = [d for d in order if d not in leaders]
        check(
            len(row[reserved]) == 8
            and set(row[reserved]) == leaders.union(rest[: 8 - len(leaders)])
        )
        for k in methods:
            if any((query, docs[i]) in truth for i in row[k][:8]):
                hits[k].add(query)
    for k in methods:
        check(len(hits[k]) == receipt["hits"][k])
        if k != reserved:
            p = receipt["versus"][k]
            check(
                len(hits[reserved] - hits[k]) == p["improved"]
                and len(hits[k] - hits[reserved]) == p["worse"]
            )
    union = set.union(*(hits[k] for k in names))
    check(
        len(hits[reserved] - union) == receipt["team_only"]
        and len(union - hits[reserved]) == receipt["lost_by_team"]
    )
    return {k: len(v) for k, v in hits.items()}


if __name__ == "__main__":
    print(json.dumps(recount(), sort_keys=True))
