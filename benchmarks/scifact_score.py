"""Score frozen R03 rankings. Retrieval is a joint MCP and evaluator result."""

import argparse
import json
import math
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from check import HERE, LOCK, digest, require, verify
from scifact import CONFIG, DATA, FILES, load


def words(text):
    return re.findall(r"[^\W_]+", text.casefold())


def bm25(corpus, queries):
    documents = list(corpus)
    postings = defaultdict(list)
    lengths = []
    for i, text in enumerate(corpus.values()):
        tokens = words(text)
        lengths.append(len(tokens))
        for term, freq in Counter(tokens).items():
            postings[term].append((i, freq))
    avg = sum(lengths) / len(documents)
    factor = [1.2 * (0.25 + 0.75 * size / avg) for size in lengths]
    ranks = {}
    for qid, query in queries.items():
        scores = np.zeros(len(documents))
        for term in dict.fromkeys(words(query)):
            matches = postings[term]
            idf = math.log((len(documents) + 1) / (len(matches) + 0.5))
            for i, freq in matches:
                scores[i] += idf * (freq * 2.2) / (freq + factor[i])
        ranks[qid] = [documents[i] for i in np.argsort(-scores, kind="stable")[:16]]
    return ranks


def metrics(rank, relevant):
    require(len(rank) == len(set(rank)) and relevant, "Malformed ranking or labels")
    discount = [1 / math.log2(i + 2) for i in range(10)]
    found = [i for i, doc in enumerate(rank[:10]) if doc in relevant]
    return (
        sum(discount[i] for i in found) / sum(discount[: len(relevant)]),
        len(found) / len(relevant),
        bool(found),
    )


def clusters(labels):
    # Shared relevant documents connect queries, including transitive overlaps.
    parent = {q: q for q in labels}

    def root(q):
        while parent[q] != q:
            q = parent[q]
        return q

    linked = {}
    for q, docs in labels.items():
        for d in docs:
            parent[root(q)] = root(linked.setdefault(d, q))
    groups = defaultdict(list)
    for i, q in enumerate(labels):
        groups[root(q)].append(i)
    return list(groups.values())


def differences(control, candidate, groups):
    delta = candidate - control
    sums = np.array([delta[g].sum(axis=0) for g in groups])
    counts = np.array(list(map(len, groups)))
    interval = None
    if len(groups) > 1:
        draws = np.random.default_rng(20261218).integers(
            len(groups), size=(2000, len(groups))
        )
        sample = sums[draws].sum(axis=1) / counts[draws].sum(axis=1)[:, None]
        interval = np.quantile(sample[:, :2], [0.025, 0.975], axis=0).T.tolist()
    return {
        "delta_ndcg": float(delta[:, 0].mean()),
        "delta_recall": float(delta[:, 1].mean()),
        "intervals_95_ndcg_recall": interval,
        "gained_hit": int((delta[:, 2] > 0).sum()),
        "lost_hit": int((delta[:, 2] < 0).sum()),
        "both_missed": int(((candidate[:, 2] + control[:, 2]) == 0).sum()),
        "improved_ndcg": int((delta[:, 0] > 0).sum()),
        "worse_ndcg": int((delta[:, 0] < 0).sum()),
    }


def score(path):
    verify()
    data = json.loads(path.read_text())
    receipt = data["receipt"]
    require(
        receipt["lock"] == LOCK
        and receipt["inventory"] == digest(FILES)
        and receipt["adapter"] == digest(HERE / "scifact.py")
        and receipt["transport"] == digest(HERE / "check.py")
        and receipt["engine"] == CONFIG["engine"],
        "Receipt changed",
    )
    corpus, queries = load()
    ranks = data["ranks"]
    require(set(queries) == set(ranks), "Missing queries")
    start = time.monotonic()
    lexical = bm25(corpus, queries)
    bm25_ms = (time.monotonic() - start) * 1000
    for q, result in ranks.items():
        require(
            len(result["e5"]) == 16
            and set(result["e5"]) == set(result["reranked"])
            and set(result["e5"]) <= corpus.keys(),
            "Shortlist changed",
        )
        result["bm25"] = lexical[q]
    with ZipFile(DATA / "scifact.zip") as archive:
        lines = archive.read("scifact/qrels/test.tsv").decode().splitlines()[1:]
    labels = {q: set() for q in queries}
    for line in lines:
        q, doc, rel = line.split("\t")
        require(
            int(rel) == 1 and doc in corpus and doc not in labels[q],
            "Invalid relevance",
        )
        labels[q].add(doc)
    groups = clusters(labels)
    scores = {
        name: np.asarray(
            [metrics(ranks[q][name], docs) for q, docs in labels.items()], dtype=float
        )
        for name in ("bm25", "e5", "reranked")
    }
    costs = {}
    for cap, rows in data["costs"].items():
        times = np.asarray([r["ms"] for r in rows])
        costs[cap] = {
            "calls": len(times),
            "p50_ms": float(np.median(times)),
            "p95_ms": float(np.quantile(times, 0.95)),
            "total_ms": float(times.sum()),
            "max_rss_kib": max(r["rss_kib"] for r in rows),
        }
    require(
        costs["embed"]["calls"]
        == math.ceil(data["passages"] / 16) + math.ceil(len(queries) / 16)
        and costs["rerank"]["calls"] == len(queries),
        "Incomplete calls",
    )
    case_ms = (
        data["shared_ms"]
        + bm25_ms / len(queries)
        + max(r["ms"] for r in data["costs"]["rerank"])
    )
    require(case_ms <= CONFIG["case_seconds"] * 1000, "Case budget")
    return {
        "receipt": receipt,
        "predictions_sha256": digest(path),
        "scorer": digest(Path(__file__)),
        "representation": data["representation"],
        "documents": len(corpus),
        "queries": len(queries),
        "groups": len(groups),
        "passages": data["passages"],
        "costs": costs,
        "max_case_ms": case_ms,
        "bm25_ms": bm25_ms,
        "summary": {
            name: {
                "ndcg_at_10": float(v[:, 0].mean()),
                "recall_at_10": float(v[:, 1].mean()),
                "hits": int(v[:, 2].sum()),
            }
            for name, v in scores.items()
        },
        "paired": {
            b + "_minus_" + a: differences(scores[a], scores[b], groups)
            for a, b in (("bm25", "e5"), ("bm25", "reranked"), ("e5", "reranked"))
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    print(json.dumps(score(parser.parse_args().predictions), indent=2, allow_nan=False))
