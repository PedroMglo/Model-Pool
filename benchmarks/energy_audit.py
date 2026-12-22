"""Independent scalar reconstruction for the fixed 24-hour, six-step supplement.

Only consumes a sealed run. No model_pool_mcp forecast or decision helpers.
"""

import json
import math
import os
import tempfile
from collections import Counter
from pathlib import Path
from statistics import median
from unittest.mock import patch

import energy_transfer as trial
from check import HERE, LOCK, digest, require

RULES = (
    "point",
    "band",
    "level_transfer",
    "analog",
    "seasonal_naive",
    "phase_rate",
    "observed",
    "phase_residual",
    "residual",
    "neighbors",
)
PRICES = (1, 5, 20)


def estimate(values, start, available):
    """Scalar calculation. No use of samples at or after start."""
    delta = median(values[start - i] - values[start - 24 - i] for i in (1, 2, 3))
    level = [v + delta for v in values[start - 24 : start - 18]]
    count = min(6, available - 1)
    earlier = [start - 24 * k for k in range(1, count + 1)]
    diffs = [values[start - 1] - values[t - 1] for t in earlier]
    nearest = min(map(abs, diffs))
    weights = [1.0 if d == 0 else (nearest / abs(d)) ** 2 for d in diffs]
    total = sum(weights)
    analog = []
    for j in range(6):
        candidates = [
            values[t + j] + shift for t, shift in zip(earlier, diffs, strict=True)
        ]
        value = sum((w / total) * x for w, x in zip(weights, candidates, strict=True))
        analog.append(min(max(value, min(candidates)), max(candidates)))
    return level, analog


def point_estimates(seq, limit):
    records = []
    for t in range(168, len(seq) - 5, 6):
        level, analog = estimate(seq, t, 7)
        point = [(a + b) / 2 for a, b in zip(level, analog, strict=True)]
        width = [0.0] * 6
        # The 90th empirical percentile of four absolute residuals is the max.
        for days_back in range(1, 5):
            then = t - 24 * days_back
            a, b = estimate(seq, then, 7 - days_back)
            for i in range(6):
                error = abs((a[i] - seq[then + i] + (b[i] - seq[then + i])) / 2)
                width[i] = max(width[i], error)
        binary = {
            "point": max(point) > limit,
            "band": any(v + w > limit for v, w in zip(point, width, strict=True)),
            "level_transfer": max(level) > limit,
            "analog": max(analog) > limit,
            "seasonal_naive": max(seq[t - 24 : t - 18]) > limit,
        }
        records.append((point, max(point), binary, max(seq[t : t + 6])))
    return records


def frequencies(window, index, limit):
    _, point, flags, _ = window[index]
    past = window[:index]
    same = past[-4::-4] if index >= 4 else []
    near = sorted(range(index), key=lambda j: (abs(past[j][1] - point), -j))[:28]

    def count(rows, adjust):
        if len(rows) < 4:
            return int(flags["point"]), 1
        if adjust:
            return sum(
                actual - pred > limit - point for _, pred, _, actual in rows
            ), len(rows)
        return sum(actual > limit for _, _, _, actual in rows), len(rows)

    return {
        **{k: (int(v), 1) for k, v in flags.items()},
        "observed": count(past, False),
        "phase_rate": count(same, False),
        "residual": count(past, True),
        "phase_residual": count(same, True),
        "neighbors": count([past[j] for j in near], False),
    }


def reconstruct(window, limit):
    """Use a separate count of cost for each mistaken historical vote."""
    losses = {p: dict.fromkeys(RULES, 0) for p in PRICES}
    for i, (_, _, _, actual) in enumerate(window):
        votes = frequencies(window, i, limit)
        if i + 1 == len(window):
            break
        for method, (events, n) in votes.items():
            for price in PRICES:
                alert = events * (1 + price) > n
                if alert != (actual > limit):
                    losses[price][method] += 1 if alert else price
    issued = {}
    for price in PRICES:
        selected = min(RULES, key=losses[price].get)
        signals = {
            rule: yes * (price + 1) > total for rule, (yes, total) in votes.items()
        }
        issued[str(price)] = {
            "flags": signals,
            "loss": losses[price],
            "alert": signals[selected],
            "selected": selected,
        }
    return issued


def audit_series(name, seq, files):
    limit = sorted(seq[:840])[797]
    computed = point_estimates(seq, limit)
    stats = Counter()
    max_error = 0
    disagreements = Counter()
    for j in range(len(computed) - 112):
        path = trial.WORK / f"{name}-{j}.json"
        require(digest(path) == files[path.name], "Prediction drift")
        row = json.loads(path.read_text())["rows"]["capacity_alert"]
        stats["eligible"] += 1
        if "error" in row:
            stats["failed"] += 1
            continue
        history = computed[j : j + 113]
        error = max(
            abs(a - b) for a, b in zip(history[-1][0], row["point"], strict=True)
        )
        max_error = max(max_error, error)
        stats["point_within_tolerance"] += math.isclose(error, 0, abs_tol=1e-8)
        expected = reconstruct(history, limit)
        for key, claim in row["decisions"].items():
            stats["decisions"] += 1
            correct = expected[key]
            stats["agreed"] += claim["alert"] == correct["alert"]
            stats["same_rule"] += claim["selected"] == correct["selected"]
            for field in ("flags", "loss"):
                for method in RULES:
                    stats[field + "_checked"] += 1
                    if claim[field][method] != correct[field][method]:
                        disagreements[field + "_" + method] += 1
        signature = "".join(str(int(row["decisions"][str(k)]["alert"])) for k in PRICES)
        stats["pattern_" + signature] += 1
        stats["reversals"] += "10" in signature
    return {"counts": stats, "max_abs_error": max_error, "discrepancies": disagreements}


def report():
    path = HERE / "results/energy-transfer.json"
    data = json.loads(path.read_text())
    grid, pin = trial.pin()
    receipt = trial.WORK / "seal"
    meta = json.loads(receipt.read_text())
    require(
        pin == data["receipt"] == json.loads(trial.PLAN.read_text())
        and meta["plan"] == digest(trial.PLAN)
        and digest(receipt) == data["sealed"]
        and pin["rules"] == list(RULES),
        "Seal",
    )
    require(
        pin["history"] == 840 and pin["period"] == 24 and pin["step"] == 6,
        "Audit scope",
    )
    series = {k: audit_series(k, y, meta["hashes"]) for k, y in grid.items()}
    return {
        "protocol": LOCK,
        "source": digest(path),
        "adapter": digest(Path(__file__)),
        "scope": "Independent scalar reconstruction of the new strategy on shared hourly inputs. Absolute point tolerance 1e-8. Compare all past cost totals, issued votes, selected rules and alerts exactly. Pattern bits ordered by miss price 1, 5, 20. A 1 followed by 0 counts as a reversal. No claim about future accuracy or independent data.",
        "series": series,
    }


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as d,
        patch.dict(os.environ, XDG_RUNTIME_DIR=d, MODEL_POOL_HOME=d),
    ):
        print(json.dumps(report(), indent=2, allow_nan=False))
