"""Synthetic comparisons using the engine test fixtures. Include tests on PYTHONPATH."""

import json
from collections import Counter
from itertools import permutations, product

from check import HERE, digest, require
from test_qualification import experiment

from model_pool_mcp.qualification import SelectionLimits, select


def run():
    stats = Counter()
    limits = SelectionLimits(minimum_coverage=0.8, score_limit=0.96)
    for count in product([None, 100, 101], repeat=3):
        rows = []
        for j in ("aa", "bb"):
            for k, n in enumerate(count):
                base = experiment(j, str(k))
                d = (
                    None
                    if n is None
                    else base.decisions.model_copy(
                        update={"unambiguous": n, "selected_correctly": n}
                    )
                )
                rows.append(base.model_copy(update={"decisions": d}))
        distinct = set(count) - {None}
        for order in permutations(range(3)):
            try:
                answer = select(
                    [rows[i + offset] for offset in (3, 0) for i in order], limits
                )
            except ValueError as exc:
                require(
                    len(distinct) > 1 and "population mismatch" in str(exc),
                    "Unexpected rejection",
                )
                stats["rejected"] += 1
            else:
                require(len(distinct) <= 1, "Accepted incompatible populations")
                expected = (
                    str(next(i for i, n in enumerate(count) if n)) if distinct else None
                )
                require(answer["choice"] == expected, "Unexpected winner")
                stats["choice" if distinct else "defer"] += 1
    return {
        "adapter": digest(HERE / "fitcost_grid.py"),
        "fixture": digest(HERE.parent / "tests/test_qualification.py"),
        "engine": digest(HERE.parent / "src/model_pool_mcp/qualification.py"),
        "counts": dict(stats),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
