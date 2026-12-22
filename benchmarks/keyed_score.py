"""Audit every link and original field offset against sealed component calls."""

import json
from collections import Counter
from pathlib import Path

import keyed_trial as k
from check import LOCK, digest, require

b, t = k.b, k.t


def expected(edges, fields, review):
    """Expand offsets independently from the engine's original-line group rule."""

    def original(n):
        return 2 + n + n // 4

    result = []
    for i, j in sorted(edges):
        lines = sorted(
            [original(u), original(v)] for u, v in fields if (u // 4, v // 4) == (i, j)
        )
        require(len(lines) == 4, "Incomplete support")
        result.append(
            {
                "source_index": i,
                "target_index": j,
                "heading_lines": [5 * i + 1, 5 * j + 1],
                "support": 4,
                "line_pairs": lines,
                **({"verified": False} if review else {}),
            }
        )
    return result


def compare(keys, rows, row):
    q, a, z = (
        rows[t.name(m, p, 0)]
        for m, p in (("question", t.BASE), ("fields", t.BASE), ("fields", t.PEER))
    )
    proposals, first, second = (set(map(tuple, r["links"])) for r in (q, a, z))
    anchors = proposals & first
    pending = proposals - anchors
    extra = pending & second
    added = extra if anchors else set()
    for links, raw, mode, review in [
        (anchors, a, "links", False),
        (added, z, "suggestions", True),
    ]:
        require(
            row[mode] == expected(links, raw["fields"], review), "Pair or field drift"
        )
    consulted = bool(anchors and pending)
    reason = (
        "insufficient_alignment_support"
        if not anchors
        else ("reviewed" if consulted else "all_anchored")
    )
    require(
        row["reason"] == reason and (not anchors or row["proposed"] == len(proposals)),
        "Trigger",
    )
    stages = [q, a] + ([z] if consulted else [])
    require(
        row["steps"] == 1 + sum(r["steps"] - 1 for r in stages) <= 64
        and row["loads"] == sum(r["loads"] for r in stages),
        "Actual cost",
    )
    stats = k.old.s.replay.classify
    initial = stats(*keys, anchors)[0]
    trial = stats(*keys, anchors | added)[0]
    return {
        **initial,
        "suggested": len(added),
        "true_suggestions": stats(*keys, added)[0]["correct"],
        "with_review_loss": trial["loss"],
        "suppressed": len(extra - added),
        "suppressed_true": stats(*keys, extra - added)[0]["correct"],
        "peer_calls": int(consulted),
        "peer_without_addition": int(consulted and not added),
        "abstained": int(not anchors),
        "peer_loads": z["loads"] * consulted,
        "skipped_loads": z["loads"] * (not consulted),
        "steps": row["steps"],
        "loads": row["loads"],
        "seconds": row["seconds"],
        "parity": 3 * int(bool(row["controls"])),
        "capped": int(bool(row["controls"])),
        "denials": row["denials"],
        "n": 1,
    }


def score():
    pin = b.read(k.PLAN)
    receipt = k.receipt()
    require(pin == k.freeze() and b.read(k.WORK / "seal") == receipt, "Seal")
    cases, _ = k.inventory()
    sources = {name: k.old.inputs(name) for name in k.NAMES}
    results = {name: {v: Counter() for v in t.VIEWS} for name in k.NAMES}
    peak = 0
    maximum = 0
    for j, (name, i, view, _) in enumerate(cases):
        sample = b.read(k.WORK / str(j))
        row = sample["row"]
        require(
            sample["protocol"] == "2025-11-25"
            and 0 < row["seconds"] <= pin["request"]["policy"]["max_seconds"]
            and row["seconds"] <= sample["elapsed"] < pin["timeout"]
            and row["denials"] == 2
            and row["controls"] == 4 * int(i == 0 and view == "partial")
            and 0 < row["peak"] <= pin["request"]["policy"]["max_mib"] * 1024,
            "Receipt",
        )
        root, groups, _, _ = sources[name]
        inputs = b.read(root / str(i))["cases"][view]
        results[name][view].update(compare(groups[i][view], inputs, row))
        peak = max(peak, row["peak"])
        maximum = max(maximum, row["steps"])
    return {
        "lock": LOCK,
        "receipt": receipt,
        "scorer": digest(Path(__file__)),
        "results": results,
        "maximum_steps": maximum,
        "peak_kib": peak,
        "type": "engineering-replay",
        "automatic_suggestions": 0,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
