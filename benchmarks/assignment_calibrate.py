"""Descriptive threshold study. Only the already scored cascade applications."""

import json
from collections import Counter
from pathlib import Path

import assignment_dev as dev
from check import HERE, LOCK, digest, require

from model_pool_mcp.assignment import assignment_gaps
from model_pool_mcp.search import _assignment_weights as weights
from model_pool_mcp.search import _cascade_pairs

THRESHOLDS = (1, 2000, 5000, 10000, 15000, 20000, 30000, 40000, 50000, 75000, 100000)


def report():
    receipt = json.loads((dev.ROOT / "seal").read_text())
    require(
        receipt["adapter"] == digest(Path(dev.__file__))
        and receipt["original"] == digest(dev.main.WORK / "seal"),
        "Input identity",
    )
    counts, selected = {}, {}
    for filename, sha in receipt["files"].items():
        path = dev.ROOT / filename
        require(digest(path) == sha, "Matrix changed")
        record = json.loads(path.read_text())
        first, peer = record["matrices"].values()
        answers = record["answers"]
        name = filename.rsplit("-", 1)[0]
        mean = [
            [(x + y) / 2 for x, y in zip(row, other, strict=True)]
            for row, other in zip(first, peer, strict=True)
        ]
        for scenario in ("complete", "missing"):
            targets = [
                j for j in range(len(answers)) if scenario == "complete" or j % 5
            ]
            data = [[row[j] for j in targets] for row in mean]
            for k in (0, 4, 8):
                gaps = assignment_gaps(weights(data, k), lambda: None)
                if k == 4:
                    a, b = (
                        [[r[j] for j in targets] for r in mat] for mat in (first, peer)
                    )
                    anchors, more, conflicts = _cascade_pairs(
                        a, b, data, assignment=gaps
                    )
                    links = [(i, targets[j]) for i, j in anchors | more]
                    selected.setdefault(scenario, {}).setdefault(
                        name, Counter()
                    ).update(
                        eligible=len(data),
                        targets=len(targets),
                        conflicts=conflicts,
                        anchors=len(anchors),
                        accepted=len(links),
                        correct=sum(answers[i] == j for i, j in links),
                        wrong_on_missing=sum(
                            answers[i] not in targets for i, j in links
                        ),
                    )
                for threshold in THRESHOLDS:
                    group = (
                        counts.setdefault(scenario, {})
                        .setdefault(str(k), {})
                        .setdefault(str(threshold), {})
                        .setdefault(name, Counter())
                    )
                    keep = [
                        (i, targets[j]) for (i, j), g in gaps.items() if g >= threshold
                    ]
                    group.update(
                        eligible=len(data),
                        targets=len(targets),
                        accepted=len(keep),
                        correct=sum(answers[i] == j for i, j in keep),
                        wrong_on_missing=sum(
                            answers[i] not in targets for i, j in keep
                        ),
                    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "capture": receipt["adapter"],
        "solver": digest(HERE.parent / "src/model_pool_mcp/assignment.py"),
        "seal": digest(dev.ROOT / "seal"),
        "scope": "Development only. Replay of a completed translation trial. Remove target indices divisible by five for the missing track. Vary local background size and minimum assignment loss in millionths. Not new MCP evidence.",
        "counts": counts,
        "choice": "Explored strict primary anchors, secondary conflicts, joint reciprocal agreement and cascade alternatives. Selected four neighbours, minimum loss 40000 or positive loss with reciprocal agreement by both encoders. Prefer precision over maximal coverage on both tracks.",
        "selected": selected,
        "search": digest(HERE.parent / "src/model_pool_mcp/search.py"),
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
