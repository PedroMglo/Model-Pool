"""Offline participant ablations on the complete, previously studied M3 monthly archive."""

import json
import math
import statistics
import time

from monthly_review import SHA, score, series

from model_pool_mcp.statistics import capacity_plan, forecast

METHODS = (
    "last",
    "seasonal_naive",
    "linear_trend",
    "recent_trend",
    "recent_mean",
    "seasonal_level",
)


def evaluate(history, target):
    data = {"values": history, "horizon": 18, "period": 12}
    # The stress threshold depends only on the prefix.
    capacity = max(history[-12:])
    variants = {"team": (), **{f"without_{m}": (m,) for m in METHODS}}
    losses, times, alerts = {}, {}, {}
    for name, omitted in variants.items():
        start = time.perf_counter()
        out = forecast(data, omit=omitted, research=name == "team")
        times[name] = (time.perf_counter() - start) * 1000
        losses[name] = score(target, out["forecast"])
        alerts[name] = bool(capacity_plan(out, capacity)["exceeded_steps"])
        if name == "team":
            team = out
    for name, values in team["candidates"].items():
        losses[name] = score(target, values)
        alerts[name] = max(values) > capacity
    # Fixed adaptive challenger. Only a strictly better validation score admits blending.
    winner = min(team["validation_mae"], key=team["validation_mae"].get)
    winner = "team" if winner == "weighted_ensemble" else winner
    losses["adaptive"] = losses[winner]
    alerts["adaptive"] = alerts[winner]
    return (
        losses,
        times,
        {k: v == (max(target) > capacity) for k, v in alerts.items()},
        sum(
            lo <= v <= hi
            for (lo, hi), v in zip(team["empirical_band"], target, strict=True)
        ),
    )


def summarize(split):
    rows = list(series(split))
    keys = {k for k, _, _ in rows}
    assert len(keys) == len(rows)
    losses, times, correct, hits = zip(
        *(evaluate(h, t) for _, h, t in rows), strict=True
    )
    names = sorted(set.intersection(*(set(r) for r in losses)))
    singles = set(METHODS).intersection(names)
    metrics = {}
    for k in names:
        good = sum(r[k] for r in correct)
        metrics[k] = {
            "mean_smape": statistics.fmean(r[k] for r in losses),
            "correct_capacity_decisions": good,
        }
        if k in times[0]:
            elapsed = sorted(r[k] for r in times)
            metrics[k].update(
                p50_ms=statistics.median(elapsed),
                p95_ms=elapsed[math.ceil(0.95 * len(rows)) - 1],
                ms_per_correct=sum(elapsed) / max(good, 1),
            )
    return keys, {
        "split": split,
        "series": len(rows),
        "months": 18 * len(rows),
        "empirical_band_coverage": sum(hits) / (18 * len(rows)),
        "beats_every_single": sum(
            r["team"] < min(r[k] for k in singles) for r in losses
        ),
        "worse_than_every_single": sum(
            r["team"] > max(r[k] for k in singles) for r in losses
        ),
        "team_only_correct": sum(
            r["team"] and not any(r[k] for k in singles) for r in correct
        ),
        "team_introduced_error_vs_unanimous_singles": sum(
            not r["team"] and all(r[k] for k in singles) for r in correct
        ),
        "shared_capacity_errors": sum(
            not any(r[k] for k in singles | {"team"}) for r in correct
        ),
        "variants": metrics,
    }


if __name__ == "__main__":
    dev, development = summarize("dev")
    test, evaluation = summarize("test")
    assert dev.isdisjoint(test) and len(dev | test) == 1428
    print(
        json.dumps(
            {
                "archive_sha256": SHA,
                "holdout": 18,
                "promotion": False,
                "capacity_rule": "Any exceedance of previous twelve-month maximum",
                "splits": [development, evaluation],
            },
            indent=2,
        )
    )
