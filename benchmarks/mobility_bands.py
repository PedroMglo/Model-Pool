"""Evaluate daily bands and simultaneous coverage on sealed demand forecasts."""

import json
import math
from pathlib import Path

import mobility
from check import HERE, LOCK, digest, require
from mobility_audit import inventory
from mobility_score import load

from model_pool_mcp.qualification import seal

RESULT = HERE / "results/mobility.json"
LOOKBACK = 12


def prior_bands(points, history):
    """Each entry is one previously completed week of absolute errors."""
    past = history[-LOOKBACK:]
    require(
        len(past) == LOOKBACK and all(len(w) == 7 for w in past), "Incomplete history"
    )

    def p90(errors):
        values = sorted(errors)
        return values[(9 * len(values) + 9) // 10 - 1]

    pooled = p90(e for week in past for e in week)
    maximum = p90(max(week) for week in past)
    return {
        label: [[x - radius, x + radius] for x in points]
        for label, radius in (("daily", pooled), ("weekly", maximum))
    }


def score(actual, band):
    require(len(band) == 2 and band[0] <= band[1], "Invalid limits")
    lo, hi = band
    width = hi - lo
    return {
        "below": int(actual < lo),
        "above": int(actual > hi),
        "width": width,
        "score": width + 20 * max(lo - actual, actual - hi, 0),
    }


def stats(days):
    low = sum(d["below"] for d in days)
    high = sum(d["above"] for d in days)
    return {
        "days": len(days),
        "below": low,
        "above": high,
        "covered": len(days) - low - high,
        "mean_width": math.fsum(d["width"] for d in days) / len(days),
        "mean_score": math.fsum(d["score"] for d in days) / len(days),
    }


def summary(weeks):
    complete = [w for w in weeks if len(w) == 7]
    return {
        **stats([day for w in weeks for day in w]),
        "complete_weeks": len(complete),
        "all_seven_covered": sum(
            all(not d["below"] and not d["above"] for d in w) for w in complete
        ),
        "by_lead": [stats([w[j] for w in weeks if j < len(w)]) for j in range(7)],
    }


def evaluate(windows):
    history, original = [], []
    paired = {name: [] for name in ("published", "daily", "weekly")}
    for i, (actual, prediction) in enumerate(windows):
        points = prediction["point"]
        intervals = {"published": prediction["band"]}
        if i >= LOOKBACK:
            intervals.update(prior_bands(points, history))
        require(0 < len(points) <= 7, "Invalid horizon")
        for label, limits in intervals.items():
            days = [score(v, band) for v, band in zip(actual, limits, strict=True)]
            if label == "published":
                original.append(days)
            if i >= LOOKBACK:
                paired[label].append(days)
        history.append([abs(v - x) for v, x in zip(actual, points, strict=True)])
    return {
        "full": summary(original),
        "paired": {k: summary(v) for k, v in paired.items()},
    }


def report():
    source = json.loads(RESULT.read_text())
    plan = json.loads(mobility.PLAN.read_text())
    require(
        source["receipt"] == plan
        and plan["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items()),
        "Plan mismatch",
    )
    cities = {}
    audit = HERE / "results/mobility-audit.json"
    previous = json.loads(audit.read_text())
    require(
        previous["adapter"] == digest(HERE / "mobility_audit.py")
        and previous["source"] == digest(RESULT),
        "Audit mismatch",
    )
    for city, counts in inventory()[0].items():
        group = source["results"][city]
        require(seal(load(city)) == group["evidence"], "Unsealed data")
        records = [
            (
                counts[t : t + h],
                json.loads((mobility.ROOT / city / f"{t}.json").read_text())["results"],
            )
            for t, h in mobility.blocks(len(counts))
        ]
        cities[city] = {}
        for mode in mobility.MODES:
            result = evaluate((actual, r[mode]) for actual, r in records)
            full = result["full"]
            require(
                full["days"] == group["methods"][mode]["days"]
                and full["covered"] / full["days"]
                == group["methods"][mode]["band_coverage"],
                "Coverage drift",
            )
            cities[city][mode] = result
    return {
        "protocol": LOCK,
        "source": digest(RESULT),
        "audit": digest(audit),
        "adapter": digest(Path(__file__)),
        "scope": "Post-hoc on the original predictions. Last 12 completed weeks, nearest rank 90th percentile across daily absolute errors or weekly maxima. Width plus 20 times distance outside, per day. Weekly coverage requires all seven points. Include short tails only in daily and lead summaries. No independence or nominal guarantee.",
        "cities": cities,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
