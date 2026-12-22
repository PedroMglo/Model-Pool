"""Audit only the C03 units, with no new forecasts, inference or forecasts scored."""

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from compound_inventory import INDEX, TABLE, inputs, rows

SOURCE = "https://arxiv.org/abs/2610.17794"
REFERENCE = HERE / "results/c03-context.json"
HISTORICAL = HERE / "archive/context_review_unscaled.py.txt"


def restore(history, levels):
    """Invert the shared normalization on the full finite context, before gap handling."""
    observed = [x for x in history if x is not None and math.isfinite(x)]
    if not observed or max(observed) == min(observed):
        raise ValueError("Undefined historical scale")
    if (
        len(levels) != 2
        or not all(math.isfinite(x) for x in levels)
        or levels[0] > levels[1]
    ):
        raise ValueError("Invalid level range")
    lo = min(observed)
    span = max(observed) - lo
    result = [lo + x * span / 100 for x in levels]
    if not all(math.isfinite(x) for x in result):
        raise ValueError("Unrepresentable interval")
    return result


def audit():
    verify()
    original = json.loads(REFERENCE.read_text())
    require(
        original["receipt"]["adapter"] == digest(HISTORICAL)
        and original["receipt"]["inventory"] == digest(INDEX)
        and digest(TABLE)
        == json.loads(INDEX.read_text())["C03"]["files"][
            "data/structured_effects.parquet"
        ],
        "Source",
    )
    groups = defaultdict(Counter)
    for (key, row), (other, truth) in zip(rows(), rows(True), strict=True):
        require(key == other, "Identity")
        if row["n_horizon"] > 30:
            continue
        history, _, levels = inputs(row)
        values = truth["future"]
        require(len(values) == 30 and all(math.isfinite(x) for x in values), "Targets")
        expected = [min(values), max(values)]
        finite = [x for x in history if x is not None]
        span = max(finite) - min(finite)
        group = groups[key[0]]
        group["windows"] += 1
        if span <= 0:
            group["undefined"] += 1
            continue
        # The source records levels rounded to four decimal places (percent units).
        tolerance = span * 0.00005 / 100 + 1e-8
        for label, bounds in [
            ("unscaled", levels),
            ("restored", restore(history, levels)),
        ]:
            group[label + "_matches"] += int(
                all(
                    math.isclose(x, y, abs_tol=tolerance, rel_tol=1e-10)
                    for x, y in zip(expected, bounds, strict=True)
                )
            )
    return {
        "protocol": LOCK,
        "source": SOURCE,
        "adapter": digest(Path(__file__)),
        "original": digest(REFERENCE),
        "historical_adapter": digest(HISTORICAL),
        "excluded_arms": ["supplied", "contradictory"],
        "groups": groups,
        "limitation": "Unit audit only. Independent of predictions. No second attempt or corrected test score. The original source interval and its disjoint transformation were fed as raw units and are invalid.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
