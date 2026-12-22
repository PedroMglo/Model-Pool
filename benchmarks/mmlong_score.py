"""D03 evaluator. Read page annotations only after checking all sealed predictions."""

import json
import math
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

from check import HERE, LOCK, digest, require
from mmlong_inventory import DATA, INDEX, READER, TABLE, objects
from mmlong_rank import PAGES, read
from paired import interval, paired


def truth():
    import pyarrow.parquet as pq

    files = {p.name: key for key, paths in objects().items() for p in paths}
    rows = pq.read_table(TABLE, columns=["doc_id", "evidence_pages"]).to_pylist()
    return [(files[r["doc_id"]], json.loads(r["evidence_pages"])) for r in rows]


def compare(gold, prediction):
    g, p = set(gold), set(prediction)
    require(len(p) == len(prediction), "Duplicate claim")
    return {
        "accepted": bool(p),
        "exact": bool(p and p == g),
        "f1": 2 * len(p & g) / (len(p) + len(g)) if g else None,
        "false_answer": bool(p and not g),
        "correct_refusal": not p and not g,
    }


def stats(rows):
    n = len(rows)
    accepted = sum(row["accepted"] for row in rows)
    exact = sum(row["exact"] for row in rows)
    f1 = [row["f1"] for row in rows if row["f1"] is not None]
    return {
        "n": n,
        "accepted": accepted,
        "coverage": accepted / n,
        "exact": exact,
        "precision": exact / accepted if accepted else None,
        "answerable": len(f1),
        "f1": fmean(f1) if f1 else None,
        "f1_interval": interval(
            (r["source"], r["f1"], 1) for r in rows if r["f1"] is not None
        ),
        "false_answers": sum(row["false_answer"] for row in rows),
        "correct_refusals": sum(row["correct_refusal"] for row in rows),
    }


def summarize(labels, rows, counts):
    grouped = defaultdict(lambda: defaultdict(list))
    total = found = invalid = invalid_rows = 0
    for (key, numbers), row in zip(labels, rows, strict=True):
        require(
            isinstance(numbers, list) and all(type(n) is int for n in numbers), "Labels"
        )
        gold = {f"{key}/{n}" for n in numbers}
        bad = {n for n in numbers if not 1 <= n <= counts[key]}
        invalid += len(bad)
        invalid_rows += bool(bad)
        total += len(gold)
        found += len(gold.intersection(row["shortlist"]))
        category = "none" if not gold else "one" if len(gold) == 1 else "multiple"
        for name, pages in row["predictions"].items():
            require(set(pages) <= set(row["shortlist"]), "Off-list prediction")
            outcome = compare(gold, pages)
            outcome["source"] = key
            for part in ("all", category, "invalid" if bad else "valid"):
                grouped[part][name].append(outcome)
    comparisons = {}
    for control in ("bm25", "cross"):
        if control not in grouped["all"]:
            continue
        for variant, outcomes in grouped["all"].items():
            if variant in ("refuse", control):
                continue
            pairs = list(zip(grouped["all"][control], outcomes, strict=True))
            comparisons[f"{variant}_minus_{control}"] = {
                "answerable_f1": paired(
                    (a["source"], a["f1"], b["f1"])
                    for a, b in pairs
                    if a["f1"] is not None
                ),
                "new_exact": sum(b["exact"] and not a["exact"] for a, b in pairs),
                "lost_exact": sum(a["exact"] and not b["exact"] for a, b in pairs),
                "new_false_answers": sum(
                    b["false_answer"] and not a["false_answer"] for a, b in pairs
                ),
                "prevented_false_answers": sum(
                    a["false_answer"] and not b["false_answer"] for a, b in pairs
                ),
            }
    return {
        "references": total,
        "in_shortlist": found,
        "invalid_annotations": invalid,
        "invalid_questions": invalid_rows,
        "paired": comparisons,
        "groups": {k: {m: stats(v) for m, v in g.items()} for k, g in grouped.items()},
    }


def run():
    report = read(DATA / "rank.json")
    pin = report["receipt"]
    require(
        pin["lock"] == LOCK
        and pin["adapter"] == digest(HERE / "mmlong_rank.py")
        and pin["pages"] == digest(PAGES)
        and pin["inventory"] == digest(INDEX),
        "Source",
    )
    require(all(digest(HERE / k) == v for k, v in pin["helpers"].items()), "Code")
    (manifest,) = [
        p for p in DATA.glob("rank-*/predictions.json") if digest(p) == report["sealed"]
    ]
    require(read(manifest.parent / "freeze.json") == pin, "Receipt")
    hashes = read(manifest)
    n = read(INDEX)["questions"]
    require(len(hashes) == n, "All questions")
    rows = []
    for i in range(n):
        path = manifest.parent / f"query-{i}.json"
        require(digest(path) == hashes[path.name], "Seal")
        row = read(path)
        require(row["question"] == i, "Order")
        rows.append(row)
    shared = report["setup"] / n + read(PAGES)["amortized"]
    costs = sorted(r["seconds"] + shared for r in rows)
    require(max(costs) <= pin["case_seconds"], "Case budget")
    labels = json.loads(
        subprocess.run(
            [str(READER), str(Path(__file__).resolve()), "labels"],
            check=True,
            text=True,
            capture_output=True,
            timeout=60,
        ).stdout
    )
    audits = [r["parity"] for r in rows if r["parity"]]
    methods = {}
    for mode in ("rerank", "cooperative"):
        calls = [r["costs"][mode] for r in rows]
        methods[mode] = {
            "statuses": Counter(c["status"] for c in calls),
            "issues": Counter(c["error"] for c in calls if c["error"]),
            "participants": Counter(p for c in calls for p in c["participants"]),
            "skipped": Counter(v for c in calls for v in c["skipped"].values()),
            "seconds": sum(c["seconds"] for c in calls),
            "peak_kib": max(c["peak"] or 0 for c in calls),
        }
    return {
        **report,
        **summarize(labels, rows, read(PAGES)["counts"]),
        "parity": len(audits),
        "equal": {lang: sum(a[lang] for a in audits) for lang in ("pt", "en", "cli")},
        "methods": methods,
        "max_seconds": max(costs),
        "p95": costs[math.ceil(0.95 * n) - 1],
        "p50": costs[math.ceil(0.5 * n) - 1],
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        require(sys.argv[1:] == ["labels"], "Selector")
        print(json.dumps(truth()))
    else:
        print(json.dumps(run(), indent=2, allow_nan=False))
