"""M05. Score inclusive turn intervals only after all ranks have been sealed."""

import json
import math
from collections import Counter, defaultdict
from statistics import fmean

from check import HERE, digest, require
from paired import interval, paired
from qmsum_rank import BLOCK, DATA, INDEX, exported, read


def spans(values, n):
    intervals = []
    for lo, hi in values:
        lo, hi = int(lo), int(hi)
        require(0 <= lo <= hi < n, "Interval")
        intervals.append(set(range(lo, hi + 1)))
    require(intervals, "Missing labels")
    return intervals


def selected(ids, meeting, n):
    turns = set()
    for name in ids:
        key, offset = name.split("/")
        start = int(offset)
        require(
            key == meeting and 0 <= start < n and start % BLOCK == 0, "Invalid location"
        )
        turns.update(range(start, min(n, start + BLOCK)))
    return turns


def compare(chosen, windows):
    gold = set.union(*windows)
    common = len(gold & chosen)
    return {
        "f1": 2 * common / (len(gold) + len(chosen)),
        "tp": common,
        "gold": len(gold),
        "predicted": len(chosen),
        "intervals": len(windows),
        "intersected": sum(bool(w & chosen) for w in windows),
        "contained": sum(w <= chosen for w in windows),
    }


def summarize(records):
    count = len(records)
    totals = Counter()
    for _, value in records:
        totals.update(value)
    return {
        "queries": count,
        "macro_f1": fmean(x["f1"] for _, x in records),
        "interval": interval((unit, x["f1"], 1) for unit, x in records),
        "micro_f1": 2 * totals["tp"] / (totals["gold"] + totals["predicted"]),
        "intervals": totals["intervals"],
        "intersected": totals["intersected"],
        "contained": totals["contained"],
        "predicted": totals["predicted"],
        "relevant": totals["gold"],
        "correct": totals["tp"],
    }


def run():
    report = read(DATA / "resumed.json")
    pin = report["receipt"]
    require(
        pin["adapter"] == digest(HERE / "qmsum_rank.py")
        and pin["inventory"] == digest(INDEX)
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Receipt",
    )
    (path,) = [
        p for p in DATA.glob("rank-*/predictions.json") if digest(p) == report["sealed"]
    ]
    require(read(path.parent / "freeze.json") == pin, "Freeze")
    manifest = read(path)
    require(len(manifest) == 847, "Missing")
    rows = []
    for i in range(len(manifest)):
        p = path.parent / f"query-{i}.json"
        require(manifest[p.name] == digest(p), "Query changed")
        row = read(p)
        require(row["question"] == i, "Order")
        rows.append(row)
    labels = [(m, r) for m in exported(True) for r in m["labels"]]
    reports = defaultdict(lambda: defaultdict(list))
    for (m, truth), row in zip(labels, rows, strict=True):
        windows = spans(truth, m["length"])
        for method, ids in {
            **row["predictions"],
            "shortlist": row["shortlist"],
        }.items():
            require(set(ids) <= set(row["shortlist"]), "Off-list selection")
            chosen = selected(ids, m["key"], m["length"])
            reports[m["split"]][method].append((m["unit"], compare(chosen, windows)))
    splits = {}
    for part, methods in reports.items():
        scores = {method: summarize(outcomes) for method, outcomes in methods.items()}
        control = methods["bm25_three"]
        comparison = paired(
            (k, a["f1"], b["f1"])
            for (k, a), (_, b) in zip(control, methods["consensus_three"], strict=True)
        )
        splits[part] = {"scores": scores, "consensus_minus_bm25_three": comparison}
    parity = [r["parity"] for r in rows if r["parity"]]
    costs = sorted(
        r["seconds"] + report["setup"] / len(rows)
        for r in rows
        if r["seconds"] is not None
    )
    require(len(costs) == 846, "Timing")
    return {
        "measured": len(costs),
        **report,
        "splits": splits,
        "audits": len(parity),
        "equal": {lang: sum(a[lang] for a in parity) for lang in ("pt", "en", "cli")},
        "shortened": sum(r["shortened"] for r in rows),
        "passages": sum(len(r["shortlist"]) for r in rows),
        "peak_kib": max(c["peak"] or 0 for r in rows for c in r["costs"].values()),
        "p50": costs[len(costs) // 2],
        "p95": costs[math.ceil(0.95 * len(costs)) - 1],
        "case_max": max(costs),
        "methods": {
            name: {
                "statuses": dict(Counter(r["costs"][name]["status"] for r in rows)),
                "seconds": sum(
                    r["costs"][name]["seconds"]
                    for r in rows
                    if r["seconds"] is not None
                ),
            }
            for name in ("rerank", "cooperative")
        },
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
