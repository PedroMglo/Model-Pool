"""Bounded rolling-origin decisions for the risk of a peak in a whole horizon."""

from math import fsum, isfinite

from .errors import PoolError
from .native import require
from .seasonal import phase_batch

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
CYCLES = 7
MAX_ORIGINS = 128
MIN_SAMPLE = 4


def offsets(length, period, horizon):
    if not period or not 1 <= horizon <= period or period % horizon:
        raise PoolError("invalid_input", "Horizon must divide the period")
    count = min(MAX_ORIGINS, (length - CYCLES * period) // horizon)
    if count < MIN_SAMPLE:
        raise PoolError(
            "invalid_input", "Supply seven cycles plus at least four complete horizons"
        )
    return list(range(length - count * horizon, length, horizon))


def calibrate(history, start, period, point, limit):
    """Count historical exceedances. The just-issued window has no outcome yet."""
    phase = [r for r in history if (start - r[0]) % period == 0]
    neighbors = sorted(history, key=lambda r: (abs(r[1] - point), -r[0]))[:28]

    def count(rows, adjust=False):
        if len(rows) < MIN_SAMPLE:
            return int(point > limit), 1
        positives = sum(
            actual - peak > limit - point if adjust else actual > limit
            for _, peak, actual in rows
        )
        return positives, len(rows)

    return {
        "phase_rate": count(phase),
        "observed": count(history),
        "phase_residual": count(phase, True),
        "residual": count(history, True),
        "neighbors": count(neighbors),
    }


def signal(positive, total, costs):
    return positive * costs["miss"] > (total - positive) * costs["false_alarm"]


def strategy(selector):
    return "rolling_brier_v1" if selector == "brier" else "rolling_origin_v1"


def brier_scores(records):
    """Score only resolved forecasts. Binary votes have probability zero or one."""
    past = records[:-1]
    return {
        name: fsum(
            ((votes[name][0] - int(excess) * votes[name][1]) / votes[name][1]) ** 2
            for votes, excess in past
        )
        / len(past)
        for name in RULES
    }


def price_conflict(items):
    """A higher relative cost of omission switches off an active alert."""
    return any(
        a["alert"]
        and not b["alert"]
        and a["costs"]["miss"] * b["costs"]["false_alarm"]
        < b["costs"]["miss"] * a["costs"]["false_alarm"]
        for a in items
        for b in items
    )


def choose(records, costs, brier=None):
    scores = {}
    for name in RULES:
        fp = fn = 0
        for votes, excess in records[:-1]:
            flag = signal(*votes[name], costs)
            fp += int(flag and not excess)
            fn += int(not flag and excess)
        scores[name] = {
            "false_alarms": fp,
            "misses": fn,
            "loss": fp * costs["false_alarm"] + fn * costs["miss"],
            "alert": signal(*records[-1][0][name], costs),
        }
    winner = min(RULES, key=brier.get if brier else lambda k: scores[k]["loss"])
    return {
        "selected": winner,
        "alert": scores[winner]["alert"],
        "costs": costs,
        "candidates": scores,
    }


def capacity_alert(data):
    """Fit the same two peak predictors at every past origin and at now."""
    try:
        import numpy as np
    except ImportError as exc:
        raise PoolError("missing_dependency", "Peak alerts require NumPy") from exc
    y = data["values"]
    p, h, cap = data["period"], data["horizon"], data["capacity"]
    origins = offsets(len(y), p, h)
    times = [*origins, len(y)]
    windows = np.asarray([y[t - CYCLES * p : t] for t in times], dtype=float)
    batch = phase_batch(windows, p, h, peak=True)
    records, history = [], []
    for i, t in enumerate(times):
        point = float(batch["forecast"][i].max())
        upper = float((batch["forecast"][i] + batch["widths"][i]).max())
        if not isfinite(point) or not isfinite(upper):
            raise PoolError("invalid_output", "Nonfinite historical prediction")
        level, analog = batch["candidates"][i]
        votes = {
            "point": (int(point > cap), 1),
            "band": (int(upper > cap), 1),
            "level_transfer": (int(level.max() > cap), 1),
            "analog": (int(analog.max() > cap), 1),
            "seasonal_naive": (int(max(y[t - p : t - p + h]) > cap), 1),
            **calibrate(history, t, p, point, cap),
        }
        if t == len(y):
            records.append((votes, None))
        else:
            actual = max(y[t : t + h])
            records.append((votes, actual > cap))
            history.append((t, point, actual))
    point = batch["forecast"][-1]
    widths = batch["widths"][-1]
    names = batch["names"]
    selector = data.get("alert_selector")
    brier = brier_scores(records) if selector == "brier" else None
    decisions = [
        choose(records, costs, brier)
        for costs in [data["alert_costs"], *data.get("alert_scenarios", [])]
    ]
    conflict = price_conflict(decisions)
    limitations = [
        "Experimental horizon alert. A cost-sensitive alert can disagree with the point forecast.",
        "Historical rules use the point alert below four examples. Frequencies are descriptive. No guarantee of future performance.",
    ]
    if conflict:
        limitations.append(
            "Price conflict. A higher relative miss cost removed an alert. Review before acting."
        )
    return {
        "method": "weighted_ensemble",
        "period": p,
        "validation_horizon": h,
        "forecast": point.tolist(),
        "weights": dict.fromkeys(names, 0.5),
        "validation_strategy": "peak_analog_v1",
        "origins": batch["origins"],
        "validation_mae": dict(zip(names, batch["losses"][-1].tolist(), strict=True)),
        "team_validation_mae": float(batch["team_mae"][-1]),
        "empirical_band": np.stack([point - widths, point + widths], axis=1).tolist(),
        "fallback": None,
        "alert_selection": {
            "strategy": strategy(selector),
            "price_conflict": conflict,
            **({"brier_scores": brier} if brier else {}),
            "capacity": cap,
            "origins": origins,
            "observed_excesses": sum(flag for _, flag in records[:-1]),
            "votes": {name: list(pair) for name, pair in records[-1][0].items()},
            **decisions[0],
            "scenarios": decisions[1:],
        },
        "limitations": limitations,
    }


def validate_selection(data, result):
    """Check inputs, overlaps, support, costs, tie breaks and issued decisions."""
    decision = result["alert_selection"]
    p, h = data.period, data.horizon
    times = offsets(len(data.values), p, h)
    actual = [max(data.values[t : t + h]) > data.capacity for t in times]
    found = sum(actual)
    require(
        decision["strategy"] == strategy(data.alert_selector)
        and decision["origins"] == times
        and type(decision["observed_excesses"]) is int
        and decision["capacity"] == data.capacity
        and decision["observed_excesses"] == found
        and set(decision["votes"]) == set(RULES),
        "invalid_output",
    )
    support = {name: 1 for name in RULES}
    for name in ("observed", "residual"):
        support[name] = len(times)
    support["neighbors"] = min(28, len(times))
    phase = [
        flag
        for t, flag in zip(times, actual, strict=True)
        if (len(data.values) - t) % p == 0
    ]
    if len(phase) >= MIN_SAMPLE:
        support["phase_rate"] = support["phase_residual"] = len(phase)
    votes = decision["votes"]
    point = int(max(result["forecast"]) > data.capacity)
    require(
        votes["point"] == [point, 1]
        and votes["observed"][0] == found
        and votes["seasonal_naive"][0]
        == int(
            max(data.values[len(data.values) - p : len(data.values) - p + h])
            > data.capacity
        )
        and votes["band"][0]
        == int(max(high for _, high in result["empirical_band"]) > data.capacity)
        and votes["phase_rate"][0]
        == (sum(phase) if len(phase) >= MIN_SAMPLE else point)
        and (len(phase) >= MIN_SAMPLE or votes["phase_residual"][0] == point),
        "invalid_output",
    )
    for name, (positive, total) in votes.items():
        require(
            type(total) is int
            and type(positive) is int
            and 0 <= positive <= total == support[name],
            "invalid_output",
        )
    require(len(decision["scenarios"]) == len(data.alert_scenarios), "invalid_output")
    brier = decision.get("brier_scores")
    if data.alert_selector == "brier":
        require(
            isinstance(brier, dict)
            and set(brier) == set(RULES)
            and all(type(x) is float and 0 <= x <= 1 for x in brier.values())
            and decision.get("price_conflict") is False,
            "invalid_output",
        )
    else:
        require("brier_scores" not in decision, "invalid_output")
    items = [decision, *decision["scenarios"]]
    for item, cost in zip(
        items,
        [data.alert_costs, *data.alert_scenarios],
        strict=True,
    ):
        scores = item["candidates"]
        require(
            set(scores) == set(RULES)
            and item["costs"] == cost.model_dump()
            and all(type(value) is int for value in item["costs"].values()),
            "invalid_output",
        )
        for name, row in scores.items():
            fp, fn = row["false_alarms"], row["misses"]
            require(
                type(fp) is int
                and type(fn) is int
                and type(row["loss"]) is int
                and 0 <= fp <= len(times) - found
                and 0 <= fn <= found
                and row["loss"] == fp * cost.false_alarm + fn * cost.miss
                and row["alert"] is signal(*votes[name], cost.model_dump()),
                "invalid_output",
            )
        if brier:
            for name in RULES[:5]:
                row = scores[name]
                require(
                    brier[name] == (row["false_alarms"] + row["misses"]) / len(times),
                    "invalid_output",
                )
        wanted = min(
            RULES,
            key=brier.get if brier else lambda name, rows=scores: rows[name]["loss"],
        )
        require(
            item["selected"] == wanted and item["alert"] is scores[wanted]["alert"],
            "invalid_output",
        )
    require(decision.get("price_conflict") is price_conflict(items), "invalid_output")
