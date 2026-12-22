"""Exploratory fusion of existing title ranks on the training partition only."""

import argparse
import json
import time
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from check import HERE, digest, require
from encoder_review import load_train
from scifact import DATA
from scifact_score import clusters, differences, metrics

from model_pool_mcp import search


def evaluate(path):
    receipt = HERE / "results/r03-encoders.json"
    baseline = json.loads(receipt.read_text())
    require(
        baseline["receipt"]["split"] == "train"
        and digest(path) == baseline["ranks_sha256"],
        "Expected training ranks",
    )
    titles, queries, overlap = load_train()
    ranks = json.loads(path.read_text())
    require(all(set(queries) == set(arm) for arm in ranks.values()), "Missing query")
    require(
        all(
            set(rank) <= titles.keys()
            for arm in ranks.values()
            for rank in arm.values()
        ),
        "Different document collection",
    )
    teams = {
        "dual": ["e5-small", "paraphrase-minilm"],
        "all": ["bm25", "e5-small", "paraphrase-minilm"],
        "lexical_e5": ["bm25", "e5-small"],
        "lexical_minilm": ["bm25", "paraphrase-minilm"],
    }
    seconds = {}
    for name, members in teams.items():
        start = time.perf_counter()
        ranks[name] = {
            q: [
                hit["id"]
                for hit in search.fuse_rankings({m: ranks[m][q] for m in members})
            ]
            for q in queries
        }
        seconds[name] = time.perf_counter() - start
    labels = {q: set() for q in queries}
    with ZipFile(DATA / "scifact.zip") as archive:
        for line in archive.read("scifact/qrels/train.tsv").decode().splitlines()[1:]:
            q, doc, rel = line.split("\t")
            require(int(rel) == 1, "Invalid judgement")
            labels[q].add(doc)

    def report(gold):
        groups = clusters(gold)
        rows = {
            name: np.asarray(
                [metrics(rank[q], docs) for q, docs in gold.items()], dtype=float
            )
            for name, rank in ranks.items()
        }
        return {
            "queries": len(gold),
            "groups": len(groups),
            "summary": {
                name: {
                    "ndcg_at_10": float(v[:, 0].mean()),
                    "recall_at_10": float(v[:, 1].mean()),
                    "hits": int(v[:, 2].sum()),
                }
                for name, v in rows.items()
            },
            "paired": {
                b + "_minus_" + a: differences(rows[a], rows[b], groups)
                for a, b in (
                    ("e5-small", "dual"),
                    ("e5-small", "all"),
                    ("e5-small", "lexical_e5"),
                    ("dual", "all"),
                    ("lexical_e5", "all"),
                    ("lexical_minilm", "all"),
                )
            },
        }

    return {
        "ranks_sha256": digest(path),
        "source": digest(receipt),
        "algorithm": digest(Path(search.__file__)),
        "evaluator": digest(Path(__file__)),
        "seconds": seconds,
        "teams": teams,
        "train": report(labels),
        "without_shared_texts": report(
            {q: s for q, s in labels.items() if q not in overlap}
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ranks", type=Path)
    print(json.dumps(evaluate(parser.parse_args().ranks), indent=2, allow_nan=False))
