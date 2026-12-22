"""Audit why relevant programs missed a frozen BM25 shortlist. Never execute them."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median

from check import HERE, digest, require
from coir_lexical import INDEX, WORK, load, prepare, read

from model_pool_mcp import lexical_index

TAG = "apps.default"
REPORT = HERE / "results/r04-lexical.json"


def audit():
    receipt = read(REPORT)
    trial = receipt["trials"][TAG]
    path = WORK / TAG
    sealed = read(path / "seal.json")
    require(
        trial["sealed"] == digest(path / "seal.json")
        and sealed["ranks"] == digest(path / "ranks.jsonl")
        and receipt["receipt"]["inventory"] == digest(INDEX)
        and receipt["receipt"]["adapter"] == digest(HERE / "coir_lexical.py")
        and receipt["receipt"]["implementation"]
        == digest(Path(lexical_index.__file__)),
        "Reference",
    )
    queries, ids, index = prepare(TAG)
    positions = {key: i for i, key in enumerate(ids)}
    docs = load(TAG, "corpus")
    labels = load(TAG, "test")
    targets = {r["query-id"]: r["corpus-id"] for r in labels if r["score"] > 0}
    require(targets.keys() == queries.keys() and len(labels) == len(queries), "Pairs")
    groups = {k: Counter() for k in ("hit", "miss")}
    ranks = []
    with (path / "ranks.jsonl").open() as stream:
        for (key, text), line in zip(queries.items(), stream, strict=True):
            query, order, seal, _ = json.loads(line)
            scores = index.scores(text)
            require(
                key == query
                and hashlib.sha256(scores).hexdigest() == seal
                and order == index.top(scores, 16),
                "Replay",
            )
            target = targets[key]
            pos = positions[target]
            score = scores[pos]
            rank = 1 + int((scores > score).sum()) + int((scores[:pos] == score).sum())
            ranks.append(rank)
            label = "hit" if pos in order else "miss"
            counts = groups[label]
            words = set(lexical_index.terms(text)) & set(
                lexical_index.terms(docs[target])
            )
            rare = any(100 * len(index.index[w][0]) <= index.size for w in words)
            counts["queries"] += 1
            counts["zero_terms"] += not words
            counts["only_digits_or_one_character"] += bool(words) and all(
                w.isdecimal() or len(w) == 1 for w in words
            )
            counts["shared_rare"] += rare
            counts["shared_rare_word"] += any(
                len(w) > 1
                and w.isalpha()
                and 100 * len(index.index[w][0]) <= index.size
                for w in words
            )
            counts["tie_at_cutoff"] += int(score == scores[order[-1]])
            counts["rank_17_100"] += 17 <= rank <= 100
            counts["rank_below_1000"] += rank > 1000
            require(
                (rank <= 16) == (pos in order) and (score == 0) == (not words), "Rank"
            )
    require(
        len(ranks) == trial["judged"]
        and groups["hit"]["queries"] == round(trial["scores"]["hit16"] * len(ranks)),
        "Reference totals",
    )
    return {
        "source": digest(REPORT),
        "adapter": digest(Path(__file__)),
        "scope": "APPS, post hoc. Replay only identical sealed vectors. Rare means present in at most 1% of corpus texts. Rare word means alphabetic with at least two characters. Counts overlap. Ranks start at 1, ties by frozen order. No alternative ranking or execution.",
        "median_rank": median(ranks),
        "groups": groups,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
