"""Post hoc context budgets over sealed M05 predictions. No new ASR or reranking."""

import json
from collections import defaultdict
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from paired import paired
from qmsum_rank import BLOCK, DATA, INDEX, exported, read
from qmsum_score import compare, selected, spans, summarize

SOURCE = HERE / "results/m05-rank.json"
BUDGETS = (3, 9, 15)
LEADERS = ("bm25", "cross", "cooperative", "e5")


def neighbours(seeds, key, length, count):
    """Expand all selected anchors in rounds, breaking ties towards earlier context."""
    if not seeds:
        return []
    selected(seeds, key, length)
    anchors = [int(s.split("/")[1]) // BLOCK for s in seeds]
    size = (length + BLOCK - 1) // BLOCK
    result = []
    for radius in range(size):
        for offset in (-radius, radius) if radius else (0,):
            for pos in anchors:
                index = pos + offset
                if 0 <= index < size and index not in result:
                    result.append(index)
                if len(result) == min(size, count):
                    return [f"{key}/{k * BLOCK}" for k in result]
    raise ValueError("Missing neighbour")


def choices(row, key, length, count):
    original = row["predictions"]
    pool = row["shortlist"]
    require(
        original["bm25_three"] == pool[:3]
        and all(set(v) <= set(pool) for v in original.values()),
        "Shortlist",
    )
    require(all(len(original[k]) <= 1 for k in LEADERS), "Single anchor")
    out = {"bm25_rank": pool[:count]}
    for k in (*LEADERS, "bm25_three"):
        out[k + "_context"] = neighbours(original[k], key, length, count)
    for k in ("cross", "cooperative"):
        seeds = list(dict.fromkeys(original[k] + pool[:3]))[:3] if original[k] else []
        out[k + "_mixed"] = neighbours(seeds, key, length, count)
    return out


def evaluate():
    verify()
    source = read(SOURCE)
    pin = source["receipt"]
    require(
        pin["protocol"] == LOCK
        and pin["inventory"] == digest(INDEX)
        and pin["adapter"] == digest(HERE / "qmsum_rank.py")
        and pin["block"] == BLOCK == 8
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Frozen meeting study",
    )
    (path,) = [
        p for p in DATA.glob("rank-*/predictions.json") if digest(p) == source["sealed"]
    ]
    require(read(path.parent / "freeze.json") == pin, "Frozen models")
    manifest = read(path)
    predictions = []
    for meeting in exported():
        for _ in meeting["questions"]:
            i = len(predictions)
            f = path.parent / f"query-{i}.json"
            require(digest(f) == manifest[f.name], "Archived response")
            row = read(f)
            require(row["question"] == i, "Query order")
            predictions.append(
                (
                    meeting["key"],
                    {
                        n: choices(row, meeting["key"], meeting["length"], n)
                        for n in BUDGETS
                    },
                )
            )
    require(len(predictions) == len(manifest) == 847, "Missing queries")
    truth = ((m, label) for m in exported(True) for label in m["labels"])
    grouped = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for (m, label), (key, by_size) in zip(truth, predictions, strict=True):
        require(key == m["key"], "Meeting mismatch")
        windows = spans(label, m["length"])
        for n, arms in by_size.items():
            for arm, ids in arms.items():
                turns = selected(ids, key, m["length"])
                require(
                    len(set(ids)) == len(ids) <= n and len(turns) <= n * BLOCK,
                    "Reading budget",
                )
                grouped[m["split"]][n][arm].append((m["unit"], compare(turns, windows)))
    report = {}
    for split, sizes in grouped.items():
        report[split] = {}
        for n, arms in sizes.items():
            control = arms["bm25_rank"]
            reports = {}
            for arm, records in arms.items():
                stats = summarize(records)
                if n == 3 and arm == "bm25_rank":
                    require(
                        stats == source["splits"][split]["scores"]["bm25_three"],
                        "Historical drift",
                    )
                stats["empty"] = sum(r["predicted"] == 0 for _, r in records)
                stats["delta_vs_rank"] = paired(
                    (k, a["f1"], b["f1"])
                    for (k, a), (_, b) in zip(control, records, strict=True)
                )
                reports[arm] = stats
            report[split][n] = reports
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "source": digest(SOURCE),
        "predictions": source["sealed"],
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "qmsum_rank.py",
                "qmsum_score.py",
                "media_inventory.py",
                "paired.py",
            )
        },
        "scope": "Retrospective joint evaluation on 847 supplied-transcript queries. Reuse sealed MCP rankings including one interruption. No fresh inference. Uniform ceilings of 3, 9 or 15 blocks of eight turns. Expand neighbours in rounds around one leader, three lexical leaders, or a model leader with lexical anchors. Empty model anchors stay empty. Compare to lexical ranking at the same ceiling. Context uses original transcripts, including turns outside the shortlist. Participant-cluster bootstrap. No promotion.",
        "splits": report,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, allow_nan=False))
