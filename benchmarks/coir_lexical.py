"""Frozen full-corpus lexical reference for the remaining CoIR configurations."""

import hashlib
import json
import math
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

from check import HERE, LOCK, digest, require
from coir_sources import DATA, DEST, INDEX, inventory

WORK = DATA / "lexical"
READER = DATA.parent / "Q05/reader/bin/python"
LIMIT = 600
SIZE = 16


def read(path):
    return json.loads(path.read_text())


def export(tag, role):
    import pyarrow.parquet as pq

    entry = read(INDEX)["trials"][tag]
    ref = entry["files"][role]
    path = DEST / entry["task"] / ref["name"]
    require(digest(path) == ref["sha256"], "Input drift")
    if role == "test":
        require((WORK / tag / "seal.json").is_file(), "Unsealed")
        return pq.read_table(
            path, columns=["query-id", "corpus-id", "score"]
        ).to_pylist()
    columns = ["_id", "text"]
    if role == "queries":
        columns.append("partition")
    rows = {}
    count = 0
    for batch in pq.ParquetFile(path).iter_batches(batch_size=2048, columns=columns):
        for r in batch.to_pylist():
            count += 1
            if role == "queries" and r["partition"] != "test":
                continue
            require(
                isinstance(r["text"], str) and r["_id"] not in rows,
                "Missing or duplicate identifier",
            )
            rows[r["_id"]] = r["text"]
    require(count == entry["sizes"][role] and rows, "Size")
    return rows


def load(tag, role):
    p = subprocess.run(
        [str(READER), str(Path(__file__).resolve()), "export", tag, role],
        stdout=subprocess.PIPE,
        timeout=240,
        check=True,
    )
    return json.loads(p.stdout)


def freeze():
    import numpy as np

    from model_pool_mcp import lexical_index
    from model_pool_mcp.policy import fingerprint

    require(inventory() == read(INDEX), "Sources")
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "helpers": {k: digest(HERE / k) for k in ("check.py", "coir_sources.py")},
        "implementation": digest(Path(lexical_index.__file__)),
        "inventory": digest(INDEX),
        "numpy": np.__version__,
        "reader": digest(READER),
        "case_seconds": LIMIT,
        "method": "Core lexical component only. Full corpus BM25 k1=1.2 b=0.75. Casefold word runs, underscores separate. Unique query terms. SHA-256 corpus ID order for ties. Raw text only. Hold out test relations until sealing complete score vectors by digest. Replay deterministic scores against digests only for full reciprocal ranks. No model or code execution.",
        "metrics": "Mean nDCG@10, reciprocal rank, hit@10 and hit@16 over judged test partition queries. Graded scores, linear gain. Report missing and unjudged separately. No independent generalization or stdio claim.",
    }


def prepare(tag):
    from model_pool_mcp.lexical_index import LexicalIndex, terms

    queries = load(tag, "queries")
    docs = load(tag, "corpus")
    ids = sorted(
        docs,
        key=lambda k: hashlib.sha256(("v1/R04/" + tag + "/" + k).encode()).digest(),
    )
    vocab = {w for q in queries.values() for w in terms(q)}
    index = LexicalIndex((docs[k] for k in ids), vocab)
    return queries, ids, index


def prediction(tag, receipt):
    started = time.monotonic()
    work = WORK / tag
    work.mkdir()
    (work / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
    queries, ids, index = prepare(tag)
    setup = time.monotonic() - started
    ranks = work / "ranks.jsonl"
    with ranks.open("x") as f:
        for key, text in queries.items():
            begin = time.monotonic()
            scores = index.scores(text)
            top = index.top(scores, SIZE)
            seal = hashlib.sha256(scores).hexdigest()
            elapsed = time.monotonic() - begin
            require(elapsed + setup / len(queries) < LIMIT, "Case deadline")
            f.write(json.dumps([key, top, seal, elapsed], allow_nan=False) + "\n")
    require(freeze() == receipt, "Drift")
    with (work / "seal.json").open("x") as f:
        json.dump(
            {
                "ranks": digest(ranks),
                "receipt": digest(work / "receipt.json"),
                "setup": setup,
                "corpus": len(ids),
                "queries": len(queries),
            },
            f,
        )


def measure(scores, top, targets):
    import numpy as np

    ideal = sum(
        v / math.log2(i + 2)
        for i, v in enumerate(sorted(targets.values(), reverse=True)[:10])
    )
    require(ideal > 0, "Positive relevance")
    actual = sum(
        targets.get(key, 0) / math.log2(i + 2) for i, key in enumerate(top[:10])
    )
    best = min(targets, key=lambda k: (-scores[k], k))
    above = int(np.count_nonzero(scores > scores[best]))
    tied = int(np.count_nonzero(scores[:best] == scores[best]))
    rank = 1 + above + tied
    require((rank <= len(top)) == (best in top), "Position")
    return {
        "ndcg10": actual / ideal,
        "rr": 1 / rank,
        "hit10": int(rank <= 10),
        "hit16": int(rank <= 16),
    }


def evaluate(tag, receipt):
    work = WORK / tag
    seal = read(work / "seal.json")
    ranks = work / "ranks.jsonl"
    require(
        receipt == read(work / "receipt.json")
        and digest(work / "receipt.json") == seal["receipt"]
        and digest(ranks) == seal["ranks"],
        "Seal",
    )
    queries, ids, index = prepare(tag)
    positions = {k: i for i, k in enumerate(ids)}
    labels = load(tag, "test")
    expected = read(INDEX)["trials"][tag]["sizes"]
    require(len(labels) == expected["test_relations"], "Test relations")
    targets = defaultdict(dict)
    for r in labels:
        key, doc, v = r["query-id"], r["corpus-id"], r["score"]
        if v > 0:
            targets[key][positions[doc]] = v
    results = []
    times = []
    summary = Counter()
    with ranks.open() as f:
        for (key, text), line in zip(queries.items(), f, strict=True):
            q, top, checksum, seconds = json.loads(line)
            scores = index.scores(text)
            require(
                q == key
                and hashlib.sha256(scores).hexdigest() == checksum
                and index.top(scores, SIZE) == top,
                "Ranking mismatch",
            )
            times.append(seconds)
            summary["empty_queries"] += not text.strip()
            summary["no_overlap"] += not scores[top[0]]
            if key in targets:
                results.append(measure(scores, top, targets[key]))
    require(
        results and digest(ranks) == seal["ranks"] and freeze() == receipt,
        "Verification",
    )
    times.sort()
    return {
        "sealed": digest(work / "seal.json"),
        "setup": seal["setup"],
        "corpus": len(ids),
        "queries": len(queries),
        "distinct_queries": len(set(queries.values())),
        "relations": len(labels),
        "judged": len(results),
        "unjudged": len(queries) - len(results),
        "missing": len(targets.keys() - queries.keys()),
        **summary,
        "seconds": sum(times),
        "p50": times[len(times) // 2],
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "max_case": max(times) + seal["setup"] / len(times),
        "scores": {k: fmean(r[k] for r in results) for k in results[0]},
    }


def run():
    os.umask(0o077)
    receipt = freeze()
    WORK.mkdir(exist_ok=True)
    trials = read(INDEX)["trials"]
    for tag in sorted(trials, key=lambda t: trials[t]["sizes"]["test_relations"]):
        work = WORK / tag
        if not work.exists():
            prediction(tag, receipt)
        require((work / "seal.json").is_file(), "Interrupted prediction")
        print(tag, flush=True)
    results = {}
    for tag in trials:
        results[tag] = evaluate(tag, receipt)
        print("scored", tag, flush=True)
    with (WORK / "report.json").open("x") as f:
        json.dump({"receipt": receipt, "trials": results}, f, indent=2, allow_nan=False)


if __name__ == "__main__":
    if sys.argv[1:2] == ["export"]:
        print(json.dumps(export(*sys.argv[2:]), ensure_ascii=False))
    elif sys.argv[1:] == ["trial"]:
        run()
    elif sys.argv[1:] == ["inventory"]:
        for tag in read(INDEX)["trials"]:
            counts = []
            for role in ("queries", "corpus"):
                rows = load(tag, role)
                counts.append([len(rows), sum(not s.strip() for s in rows.values())])
            print(tag, counts, flush=True)
    else:
        raise ValueError("Mode")
