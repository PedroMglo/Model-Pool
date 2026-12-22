"""Join the official CoIR labels only after checking every ranking."""

import json
import math
from collections import defaultdict
from statistics import fmean

from check import digest, require
from code_corpus import load
from code_transfer import WORK, corpus_ids, receipt
from paired import interval, paired

METHODS = ("bm25", "jina", "rrf", "cross", "consensus")


def quality(order, targets, documents):
    require(
        targets and sorted(order) == list(range(len(documents))), "Missing candidates"
    )
    hits = [i + 1 for i, j in enumerate(order) if j in targets]
    ideal = sum(1 / math.log2(i + 2) for i in range(min(10, len(targets))))
    true_texts = {documents[i] for i in targets}
    return {
        "ndcg10": sum(1 / math.log2(rank + 1) for rank in hits if rank <= 10) / ideal,
        "rr": 1 / min(hits),
        "hit10": int(min(hits) <= 10),
        "text_hit10": int(any(documents[j] in true_texts for j in order[:10])),
        "hit16": int(min(hits) <= 16),
    }


def cost(calls):
    values = sorted(c["seconds"] for c in calls)
    n = len(values)
    return {
        "calls": n,
        "audits": sum(c["audit"] for c in calls),
        "traced": n + 3 * sum(c["audit"] for c in calls),
        "seconds": sum(values),
        "p50": values[n // 2],
        "p95": values[math.ceil(0.95 * n) - 1],
        "peak_kib": max(c["peak_kib"] for c in calls),
        "loads": sum(c["loads"] for c in calls),
    }


def run():
    path = WORK / "seal.json"
    hashes = json.loads(path.read_text())
    require(all(digest(WORK / name) == sha for name, sha in hashes.items()), "Seal")
    require(hashes.keys() == {p.name for p in WORK.iterdir() if p != path}, "Files")
    pin = json.loads((WORK / "receipt.json").read_text())
    require(pin == receipt(), "Freeze")
    corpus = load("corpus")
    ids = corpus_ids(corpus)
    docs = [corpus[k] for k in ids]
    queries = load("queries")
    setup = json.loads((WORK / "index.json").read_text())
    rows = {}
    costs = []
    for i, k in enumerate(queries):
        key, rankings, timing = json.loads((WORK / f"rank-{i}.json").read_text())
        require(key == k and set(rankings) == set(METHODS), "Alignment")
        for order in rankings.values():
            require(sorted(order) == list(range(len(ids))), "Permutation")
        costs.append(timing)
        rows[k] = rankings
    relevant = defaultdict(set)
    labels = load("labels")
    for item in labels:
        require(
            item["score"] == 1 and item["query-id"] in queries, "Official binary label"
        )
        relevant[item["query-id"]].add(ids.index(item["corpus-id"]))
    require(len(queries) == len(labels) == len(relevant) == 180, "Missing relations")
    results = {
        k: {m: quality(order, relevant[k], docs) for m, order in r.items()}
        for k, r in rows.items()
    }
    summary = {}
    for m in METHODS:
        summary[m] = {
            name: fmean(r[m][name] for r in results.values())
            for name in ("ndcg10", "rr", "hit10", "text_hit10", "hit16")
        }
        summary[m]["ndcg_interval"] = interval(
            (queries[k], r[m]["ndcg10"], 1) for k, r in results.items()
        )
    contrasts = {}
    for a, b in [
        ("bm25", "jina"),
        ("bm25", "rrf"),
        ("jina", "rrf"),
        ("rrf", "cross"),
        ("rrf", "consensus"),
        ("cross", "consensus"),
    ]:
        counts = [(r[a]["hit10"], r[b]["hit10"]) for r in results.values()]
        contrasts[f"{b}_minus_{a}"] = {
            "ndcg10": paired(
                (queries[k], r[a]["ndcg10"], r[b]["ndcg10"]) for k, r in results.items()
            ),
            "gained": counts.count((0, 1)),
            "lost": counts.count((1, 0)),
            "both_correct": counts.count((1, 1)),
            "both_missed": counts.count((0, 0)),
        }
    return {
        "receipt": pin,
        "sealed": digest(path),
        "queries": len(queries),
        "query_groups": len(set(queries.values())),
        "corpus": len(docs),
        "distinct_texts": len(set(docs)),
        "ambiguous_targets": sum(
            docs.count(docs[next(iter(s))]) > 1 for s in relevant.values()
        ),
        "methods": summary,
        "contrasts": contrasts,
        "setup": setup["setup"],
        "representation": setup["docs"]["representation"],
        "chunks": {k: setup[k]["chunks"] for k in ("docs", "queries")},
        "execution": {
            **{k: cost(setup[k]["calls"]) for k in ("docs", "queries")},
            "rerank": cost([r["cross"] for r in costs]),
        },
        "shortened": sum(r["shortened"] for r in costs),
        "max_case_seconds": setup["setup"] / len(rows)
        + max(r["seconds"] for r in costs),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
