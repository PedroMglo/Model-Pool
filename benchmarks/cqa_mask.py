"""Sensitivity to explicit duplicate markers. Discard entire bodies without using qrels."""

import json
import re
import resource
import sys
import time

import paired
from check import HERE, digest, require
from cqa_fields import DIR, FILES, ROOT, inventory, judgments, read, save
from cqa_overlap import normalize

from examples.field_search import FieldSearch
from model_pool_mcp.qualification import seal

OUT = DIR / "masked"
PLAN = HERE / "cqa-mask-plan.json"
ARMS = ("blind", "sensitivity")


def phrases(queries):
    trie = {}
    for _, q in queries:
        node = trie
        words = normalize(q).split()
        if words:
            for word in words:
                node = node.setdefault(word, {})
            node[None] = True
    return trie


def includes(words, trie):
    for i, word in enumerate(words):
        node = trie.get(word)
        j = i + 1
        while node:
            if None in node:
                return True
            if j >= len(words):
                break
            node = node.get(words[j])
            j += 1
    return False


def omit(body, trie):
    words = normalize(body).split()
    if any(
        w in ("duplicate", "duplicates", "duplicated", "duplication") for w in words
    ) or re.search(r"/(?:questions|q)/\d+", body):
        return True
    return bool(trie and includes(words, trie))


def plan(pool, queries):
    return {
        "prior": digest(HERE / "results/cqa-overlap.json"),
        "population": seal([pool, queries]),
        "files": FILES,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "cqa_mask.py",
                "cqa_overlap.py",
                "cqa_fields.py",
                "cqa_fields_read.py",
                "cqa_score.py",
                "paired.py",
                "../examples/field_search.py",
                "../examples/passage_index.py",
            )
        },
        "primary": "Mask all bodies with explicit duplication vocabulary or question links. Keep all titles. Same normalization and scoring as combined. Sensitivity also drops bodies containing any full query token sequence. No judgments or identifiers used to choose bodies.",
        "scope": "Two exploratory sensitivity checks on the already observed corpus. Query-aware mask is not deployable evidence. Compare any known positive at eight and sixteen with the original title list. No MCP retries.",
        "max_mib": 3500,
        "max_seconds": 1200,
    }


def predict(method):
    pool, queries = inventory()
    pin = plan(pool, queries)
    require(pin == read(PLAN), "Plan")
    start = time.monotonic()
    trie = phrases(queries) if method == "sensitivity" else {}
    bodies = ["" if omit(body, trie) else body.strip() for _, _, body in pool]
    index = FieldSearch([t.strip() for _, t, _ in pool], bodies)
    built = time.monotonic()
    predictions = {qid: index.search(q.strip(), limit=16) for qid, q in queries}
    end = time.monotonic()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    require(
        0 < peak <= 1024 * pin["max_mib"] and end - start <= pin["max_seconds"],
        "Budget",
    )
    save(
        OUT / method,
        {
            "plan": digest(PLAN),
            "method": method,
            "masked": bodies.count(""),
            "build": built - start,
            "search": end - built,
            "peak": peak,
            "predictions": predictions,
        },
    )


def score():
    pool, queries = inventory()
    require(plan(pool, queries) == read(PLAN), "Plan")
    prior = read(HERE / "results/cqa-fields.json")
    require(
        digest(DIR / "seal") == prior["seal"]
        and digest(DIR / "words.json") == read(DIR / "seal")["words"],
        "Prior",
    )
    base = read(DIR / "words.json")["predictions"]
    receipts = read(OUT / "seal")
    require(
        (OUT / "stamp").read_text().strip() == digest(OUT / "seal")
        and receipts == {arm: digest(OUT / arm) for arm in ARMS},
        "Seal",
    )
    key = "qrels/english/test.tsv"
    require(digest(ROOT / key) == FILES[key], "Reference")
    labels = judgments(ROOT / key, {q for q, _ in queries}, {p[0] for p in pool})
    report = {}
    for arm in ARMS:
        data = read(OUT / arm)
        preds = data["predictions"]
        require(
            data["plan"] == digest(PLAN)
            and data["method"] == arm
            and set(preds) == set(base)
            and all(
                len(p) == len(set(p)) <= 16
                and all(type(i) is int and 0 <= i < len(pool) for i in p)
                for p in preds.values()
            ),
            "Lists",
        )
        stats = {}
        for k in (8, 16):

            def hit(rows, q, limit):
                return int(any(pool[i][0] in labels[q] for i in rows[q][:limit]))

            triples = [(q, hit(base, q, k), hit(preds, q, k)) for q, _ in queries]
            require(
                sum(r[1] for r in triples)
                == prior["methods"]["words"]["stats"][str(k)]["hits"],
                "Prior count",
            )
            stats[str(k)] = {
                "hits": sum(r[2] for r in triples),
                "paired": paired.paired(triples),
            }
        report[arm] = {
            "stats": stats,
            **{k: data[k] for k in ("build", "search", "peak", "masked")},
        }
    return {
        "plan": digest(PLAN),
        "seal": digest(OUT / "seal"),
        "methods": report,
        "promotion": False,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "pin":
        save(PLAN, plan(*inventory()))
        OUT.mkdir()
    elif action in ARMS:
        predict(action)
    elif action == "seal":
        save(OUT / "seal", {arm: digest(OUT / arm) for arm in ARMS})
        with (OUT / "stamp").open("x") as f:
            print(digest(OUT / "seal"), file=f)
    elif action == "score":
        print(json.dumps(score(), sort_keys=True, indent=2))
    else:
        raise SystemExit("pin | blind | sensitivity | seal | score")
