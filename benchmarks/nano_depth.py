"""Descriptive post-hoc depth check. Never a qualification or a profile input."""

import json
from collections import defaultdict
from pathlib import Path

from check import digest, require
from nano_build import load
from nano_rank import PLAN, RANKS, RESULT, STAMP, audit
from squad_context import read


def review():
    parts, rows, _ = audit()
    report = read(RESULT)
    require(
        report["plan"] == digest(PLAN)
        and report["rank_seal"] == digest(STAMP)
        and read(STAMP)["sha256"] == digest(RANKS),
        "Original receipt",
    )
    labels = defaultdict(set)
    for q, d in load("labels")["qrels"]:
        labels[q].add(d)
    require(
        set(labels) == set(parts["query"]) and sum(map(len, labels.values())) == 70,
        "Labels",
    )
    docs = list(parts["passage"])
    methods = {}
    for name, eight in report["hits"].items():
        ranks = [
            [j for j, i in enumerate(row[name][:8], 1) if docs[i] in labels[q]]
            for q, row in zip(parts["query"], rows, strict=True)
        ]
        require(sum(bool(r) for r in ranks) == eight, "Primary result")
        methods[name] = {
            str(n): {
                "queries": sum(bool(r) and r[0] <= n for r in ranks),
                "links": sum(i <= n for r in ranks for i in r),
            }
            for n in (1, 3, 8)
        }
    return {
        "scope": "Exploratory after observing hit at eight. No new rankings or profile decisions.",
        "primary": digest(RESULT),
        "adapter": digest(Path(__file__)),
        "queries": len(rows),
        "links": 70,
        "methods": methods,
    }


if __name__ == "__main__":
    print(json.dumps(review(), sort_keys=True, indent=2))
