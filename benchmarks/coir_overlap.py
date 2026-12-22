"""Descriptive text overlap on the sealed lexical run; no new search."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, digest, require
from coir_lexical import INDEX, WORK, load, read

REPORT = HERE / "results/r04-lexical.json"


def cleaned(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def audit(tag, trial):
    base = WORK / tag
    path = base / "seal.json"
    ranks = base / "ranks.jsonl"
    require(
        digest(path) == trial["sealed"] and digest(ranks) == read(path)["ranks"], "Seal"
    )
    corpus = load(tag, "corpus")
    queries = load(tag, "queries")
    ids = sorted(
        corpus,
        key=lambda k: hashlib.sha256(("v1/R04/" + tag + "/" + k).encode()).digest(),
    )
    freq = Counter(hashlib.sha256(t.encode()).digest() for t in corpus.values())
    target = defaultdict(set)
    for r in load(tag, "test"):
        if r["score"] > 0:
            target[r["query-id"]].add(r["corpus-id"])
    require(target.keys() == queries.keys(), "Labels")
    totals = Counter()
    with ranks.open() as f:
        for (key, question), line in zip(queries.items(), f, strict=True):
            q, top, _, _ = json.loads(line)
            require(key == q, "Join")
            relevant = target[q]
            raw = [corpus[k] for k in relevant]
            query = cleaned(question)
            in_answer = bool(query) and any(
                f" {query} " in f" {cleaned(t)} " for t in raw
            )
            totals["duplicate_target"] += any(
                freq[hashlib.sha256(t.encode()).digest()] > 1 for t in raw
            )
            totals["exact_text"] += question in raw
            totals["empty_after_cleaning"] += not query
            name = "contained" if in_answer else "other"
            totals[name] += 1
            totals[name + "_hit10"] += bool(
                relevant.intersection(ids[i] for i in top[:10])
            )
            totals[name + "_hit16"] += bool(relevant.intersection(ids[i] for i in top))
    for k in ("hit10", "hit16"):
        require(
            totals["contained_" + k] + totals["other_" + k]
            == round(trial["scores"][k] * trial["judged"]),
            "Recall",
        )
    return dict(totals)


def run():
    report = read(REPORT)
    require(
        report["receipt"]["inventory"] == digest(INDEX)
        and report["receipt"]["adapter"] == digest(HERE / "coir_lexical.py"),
        "Sources",
    )
    return {
        "source": digest(REPORT),
        "adapter": digest(Path(__file__)),
        "scope": "Post hoc. A normalized non-empty query occurs verbatim as a contiguous sequence of complete words in at least one relevant document. Casefold, ignore punctuation, split underscores. Duplicate targets use exact UTF-8 bytes. No attribution of causality or training overlap.",
        "trials": {tag: audit(tag, t) for tag, t in report["trials"].items()},
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
