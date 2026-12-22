"""Descriptive development fit on previously evaluated parallel questions."""

import json
from pathlib import Path

import pair_floor as p
from belebele_score import classify
from check import HERE, LOCK, digest, require, verify

b = p.b
ARMS = ("first", "second", "both")


def grid(arm):
    require(arm in ARMS, "Arm")
    for first in range(50, 101) if arm != "second" else (50,):
        for second in range(50, 101) if arm != "first" else (50,):
            yield first, second


def retain(rows, x, y):
    return [[i, j] for i, j, u, v in rows if u >= x / 100 and v >= y / 100]


def fit(blocks, arm):
    candidates = []
    for x, y in grid(arm):
        if any(retain(z, x, y) for _, _, _, z in blocks):
            continue
        selected = [retain(edges, x, y) for _, _, edges, _ in blocks]
        if not all(selected):
            continue
        counts = [
            classify(a, c, links)[0]
            for (a, c, _, _), links in zip(blocks, selected, strict=True)
        ]
        if any(d["wrong"] for d in counts):
            continue
        hits = [d["correct"] for d in counts]
        candidates.append((sum(hits), min(hits), -(x + y), -x, -y, hits))
    if not candidates:
        return None
    n, _, _, nx, ny, hits = max(candidates)
    return {
        "minimum": [-nx, -ny],
        "correct": n,
        "by_block": hits,
        "feasible": len(candidates),
    }


def score():
    verify()
    seal = b.read(p.ROOT / "seal")
    require(
        seal["files"] == p.receipt()
        and seal["capture"] == digest(Path(p.__file__))
        and seal["control"] == digest(HERE / "results/belebele.json")
        and p.score() == b.read(HERE / "results/belebele.json"),
        "Integrity",
    )
    groups, _ = b.inventory()
    blocks = []
    for i, group in enumerate(groups):
        rows = b.read(p.ROOT / f"{i}.json")
        old = b.read(b.WORK / f"{i}.json")
        for view in p.VIEWS:
            links = rows[view]["evidence"]
            require(
                [v[:2] for v in links] == old["cases"][view][p.MODE]["links"]
                and all(
                    len(v) == 4 and all(0.5 <= c <= 1 for c in v[2:]) for v in links
                ),
                "Replay",
            )
        blocks.append(
            (
                *group["partial"],
                rows["partial"]["evidence"],
                rows["disjoint"]["evidence"],
            )
        )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "seal": digest(p.ROOT / "seal"),
        "capture": seal,
        "order": p.NAMES,
        "arms": {arm: fit(blocks, arm) for arm in ARMS},
        "scope": "Development only. Previously observed Belebele questions, no options or passages. Filter the two scores already returned by consensus. Integer thresholds in hundredths, 50 to 100 inclusive. No partial errors, no disjoint links and some coverage in all eight partial blocks. Maximize correct links, then worst block hits, then minimize sum of floors then first floor. Single floors still depend on both models for consensus. No independent quality claim.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
