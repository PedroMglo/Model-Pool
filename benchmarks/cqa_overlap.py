"""Count explicit question references without emitting text or identifiers."""

import json
import re
from collections import Counter
from pathlib import Path

from check import HERE, digest, require
from cqa_fields import ARMS, DIR, FILES, PLAN, ROOT, inventory, judgments, plan, read

from examples.passage_index import features


def normalize(text):
    return " " + " ".join(features(text, "words")) + " "


def markers(qid, query, body):
    query, body_words = normalize(query), normalize(body)
    return {
        "query_phrase": bool(query.strip() and query in body_words),
        "question_link": bool(
            re.search(r"/(?:questions|q)/" + re.escape(qid) + r"(?!\d)", body)
        ),
        "duplicate_marker": bool(
            re.search(
                r"\b(?:possible duplicate|duplicate of|marked as duplicate)\b",
                body_words,
            )
        ),
        "any_question_link": bool(re.search(r"/(?:questions|q)/\d+", body)),
    }


def audit():
    pool, queries = inventory()
    pin = read(PLAN)
    results = HERE / "results/cqa-fields.json"
    baseline = read(results)
    require(
        plan(pool, queries) == pin
        and digest(PLAN) == baseline["plan"]
        and digest(DIR / "seal") == baseline["seal"],
        "Plan",
    )
    key = "qrels/english/test.tsv"
    require(digest(ROOT / key) == FILES[key], "Reference")
    labels = judgments(ROOT / key, {q for q, _ in queries}, {p[0] for p in pool})
    stats = {}
    for arm in ARMS:
        path = DIR / (arm + ".json")
        require(digest(path) == read(DIR / "seal")[arm], "Packet")
        preds = read(path)["predictions"]
        counts = Counter()
        for q, query in queries:
            positives = [pool[i][2] for i in preds[q][:8] if pool[i][0] in labels[q]]
            if not positives:
                continue
            flags = [markers(q, query, b) for b in positives]
            counts["hits"] += 1
            for k in flags[0]:
                counts[k] += any(f[k] for f in flags)
            counts["unmarked_positive"] += any(not any(f.values()) for f in flags)
            counts["only_marked"] += all(any(f.values()) for f in flags)
        require(
            counts["hits"] == baseline["methods"][arm]["stats"]["8"]["hits"], "Counts"
        )
        stats[arm] = dict(counts)
    return {
        "report": digest(results),
        "adapter": digest(Path(__file__)),
        "scope": "Successful lists of eight, any marked positive per query. Full query tokens contiguous, link to query ID, explicit duplicate marker or any question link. Flags can overlap and are not proof of leakage. Unmarked does not exclude other hints.",
        "methods": stats,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
