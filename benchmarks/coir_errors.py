"""Audit shortlist misses and rank changes without rerunning the models."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, digest, require
from coir_lexical import DATA, WORK, load, read

TAG = "cosqa.default"
REPORT = HERE / "results/r04-cosqa.json"
ROOT = DATA / "reordered" / TAG


def audit():
    trial = read(REPORT)
    seal = ROOT / "seal.json"
    hashes = read(seal)["hashes"]
    require(
        digest(seal) == trial["sealed"]
        and all(digest(ROOT / k) == v for k, v in hashes.items()),
        "Model seal",
    )
    source = WORK / TAG / "seal.json"
    require(
        digest(source) == trial["receipt"]["lexical"]
        and digest(source.parent / "ranks.jsonl") == read(source)["ranks"],
        "Index",
    )
    ids = sorted(
        load(TAG, "corpus"),
        key=lambda k: hashlib.sha256(("v1/R04/" + TAG + "/" + k).encode()).digest(),
    )
    target = defaultdict(set)
    for r in load(TAG, "test"):
        if r["score"] > 0:
            target[r["query-id"]].add(r["corpus-id"])
    counts = Counter()
    for i in range(trial["queries"]):
        q, methods, _, _ = read(ROOT / f"{i}.json")
        if q not in target:
            counts["unjudged"] += 1
            continue
        hits = {}
        for name, order in methods.items():
            require(
                len(order) == 16 and set(order) == set(methods["bm25"]), "Shortlist"
            )
            hits[name] = bool(target[q] & {ids[j] for j in order[:10]})
            counts[name] += hits[name]
        counts["no_candidate"] += not bool(
            target[q] & {ids[j] for j in methods["bm25"]}
        )
        for name in ("cross", "rrf"):
            pair = (hits["bm25"], hits[name])
            label = {
                (True, True): "kept",
                (False, False): "both_missed",
                (True, False): "lost",
                (False, True): "gained",
            }[pair]
            counts[name + "_" + label] += 1
    require(
        all(counts[k] == v["hit10"] for k, v in trial["scores"].items()), "Hit count"
    )
    return {
        "source": digest(REPORT),
        "adapter": digest(Path(__file__)),
        "counts": counts,
        "scope": "Post hoc. Hit at 10 by query ID. The same 16 IDs in every method. No new ranking.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
