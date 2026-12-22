"""Bounded comparison of seasonal rules with and without paired predictions."""

from itertools import combinations
from math import ceil, isfinite
from statistics import fmean, median

from .errors import PoolError
from .native import require
from .prequential import WINDOW, origins
from .seasonal import MEMBERS

MIN_WINS = WINDOW // 2 + 1


def plan_selection(mode):
    return {
        "candidates": list(MEMBERS),
        "max_pairs": 6 if mode == "seasonal_pair" else 0,
        "max_members": 2 if mode == "seasonal_pair" else 1,
        "validation_windows": WINDOW,
        "calibration_windows": WINDOW,
        "minimum_wins": MIN_WINS if mode == "seasonal_pair" else None,
        "model_calls": 0,
    }


def project(prefix, p, h, name):
    """Fixed rules used by phase_batch, with no numerical runtime dependency."""
    if name == "last":
        return [prefix[-1]] * h
    if name == "seasonal_naive":
        return prefix[-p:][:h]
    if name == "seasonal_median":
        return [median(prefix[j - i * p] for i in (1, 2, 3)) for j in range(h)]
    if name == "history_median":
        # Align complete cycles backwards from this origin, including in calibration.
        start = len(prefix) % p
        return [median(prefix[start + j :: p]) for j in range(h)]
    if name == "level_transfer":
        span = max(1, p // 8)
        shift = median(prefix[-i] - prefix[-p - i] for i in range(1, span + 1))
        return [v + shift for v in prefix[-p:][:h]]
    raise PoolError("invalid_input", "Unknown seasonal rule")


def path(values, p, h, members):
    parts = [project(values, p, h, k) for k in members]
    return [fmean(v) for v in zip(*parts, strict=True)]


def choose(history, names, paired):
    """Compare equal-weight pairs only when no individual fits perfectly."""
    scores = {name: fmean(row[(name,)] for row in history) for name in names}
    best = min(names, key=scores.get)
    selected = (best,)
    cost = scores[best]
    alternatives = {}
    if paired and cost > 0:
        for pair in combinations(names, 2):
            mean = fmean(row[pair] for row in history)
            wins = sum(row[pair] < row[(best,)] for row in history)
            alternatives["+".join(pair)] = {"mae": mean, "wins": wins}
            if wins >= MIN_WINS and mean < cost:
                selected, cost = pair, mean
    return selected, scores, best, alternatives


def select(data, *, omit, research):
    values, p, h = data["values"], data.get("period"), data["horizon"]
    offsets = origins(len(values), p, h)
    paired = data["forecast_mode"] == "seasonal_pair"
    names = tuple(k for k in MEMBERS if k not in omit)
    if not names or set(omit) - set(MEMBERS):
        raise PoolError("invalid_input", "Invalid seasonal ablation")
    losses = []
    previous = []
    errors = []
    # Fit decisions only on earlier completed blocks. Compute each rule once
    # per historical origin and reuse its path in every pair.
    for i, t in enumerate(offsets):
        if i >= WINDOW:
            members, scores, best, alternatives = choose(
                losses[-WINDOW:], names, paired
            )
            if t == len(values):
                break
        prefix = values[t - 3 * p : t]
        paths = {(k,): project(prefix, p, h, k) for k in names}
        if paired:
            for a, b in combinations(names, 2):
                paths[a, b] = [
                    (x + y) / 2 for x, y in zip(paths[a,], paths[b,], strict=True)
                ]
        actual = values[t : t + h]
        residuals = {
            key: [abs(x - v) for x, v in zip(actual, points, strict=True)]
            for key, points in paths.items()
        }
        losses.append({k: fmean(v) for k, v in residuals.items()})
        if i >= WINDOW:
            previous.append(list(members))
            errors.append(residuals[members])
    # The current origin only executes the selected rule(s).
    point = path(values, p, h, members)
    widths = [sorted(col)[ceil(0.9 * WINDOW) - 1] for col in zip(*errors, strict=True)]
    return {
        "forecast": point,
        "period": p,
        "method": members[0] if len(members) == 1 else "weighted_ensemble",
        "weights": {k: 1 / len(members) for k in members},
        "validation_mae": scores,
        "validation_strategy": data["forecast_mode"] + "_v1",
        "validation_horizon": h,
        "origins": WINDOW,
        "selection": {
            "origins": list(offsets[WINDOW:-1]),
            "prior_choices": previous,
            "best_single": best,
            "pairs": alternatives,
            "selected": list(members),
        },
        "empirical_band": [[x - w, x + w] for x, w in zip(point, widths, strict=True)],
        **(
            {"candidates": {k: project(values, p, h, k) for k in names}}
            if research
            else {}
        ),
        "fallback": None,
        "limitations": [
            "Twelve previous decisions supply empirical errors by lead. The same series feeds all rules. There is no independent confirmation or future coverage guarantee."
        ],
    }


def validate_selection(data, result):
    trace = result["selection"]
    scores = result["validation_mae"]
    pairs = trace["pairs"]
    offsets = origins(len(data.values), data.period, data.horizon)
    paired = data.forecast_mode == "seasonal_pair"
    require(
        set(scores) == set(MEMBERS)
        and all(isfinite(x) and x >= 0 for x in scores.values())
        and result["validation_strategy"] == data.forecast_mode + "_v1"
        and result["origins"] == WINDOW
        and result["validation_horizon"] == data.horizon
        and trace["origins"] == list(offsets[WINDOW:-1])
        and len(trace["prior_choices"]) == WINDOW,
        "invalid_output",
    )
    best = min(MEMBERS, key=scores.get)
    cost = scores[best]
    winner = (best,)
    options = list(combinations(MEMBERS, 2)) if paired else []
    possible = [(k,) for k in MEMBERS] + options
    require(
        trace["best_single"] == best
        and all(tuple(choice) in possible for choice in trace["prior_choices"])
        and set(pairs) == ({"+".join(pair) for pair in options} if cost > 0 else set()),
        "invalid_output",
    )
    if cost > 0:
        for pair in options:
            stats = pairs["+".join(pair)]
            wins, mean = stats["wins"], stats["mae"]
            require(
                type(wins) is int
                and 0 <= wins <= WINDOW
                and isfinite(mean)
                and mean >= 0,
                "invalid_output",
            )
            if wins >= MIN_WINS and mean < cost:
                winner, cost = pair, mean
    require(
        trace["selected"] == list(winner)
        and result["weights"] == {k: 1 / len(winner) for k in winner}
        and result["method"] == (winner[0] if len(winner) == 1 else "weighted_ensemble")
        and result["forecast"] == path(data.values, data.period, data.horizon, winner)
        and all(
            lo <= x <= hi
            for x, (lo, hi) in zip(
                result["forecast"], result["empirical_band"], strict=True
            )
        ),
        "invalid_output",
    )


def fixed_origins(length, period, horizon):
    from .seasonal import check_phase

    check_phase(length, period, horizon)
    start = length - WINDOW * horizon
    if start < 6 * period or horizon < 1:
        raise PoolError(
            "invalid_input", "Need six cycles plus twelve forecast horizons"
        )
    return range(start, length, horizon)


def fixed(data):
    """Calibrate a caller-specified rule or pair without searching alternatives."""
    names = data.get("forecast_members")
    if (
        not isinstance(names, list)
        or not 1 <= len(names) <= 2
        or any(k not in (*MEMBERS, "history_median") for k in names)
        or len(set(names)) != len(names)
    ):
        raise PoolError("invalid_input", "Choose one or two distinct seasonal rules")
    values, p, h = data["values"], data.get("period"), data["horizon"]
    offsets = fixed_origins(len(values), p, h)
    errors = {k: [] for k in names}
    residuals = []
    for t in offsets:
        prefix = values[:t] if "history_median" in names else values[t - 3 * p : t]
        actual = values[t : t + h]
        parts = {k: project(prefix, p, h, k) for k in names}
        for k, points in parts.items():
            errors[k].extend(abs(y - x) for y, x in zip(actual, points, strict=True))
        residuals.append(
            [
                abs(y - fmean(points))
                for y, points in zip(
                    actual, zip(*parts.values(), strict=True), strict=True
                )
            ]
        )
    point = path(values, p, h, names)
    widths = [
        sorted(col)[ceil(0.9 * WINDOW) - 1] for col in zip(*residuals, strict=True)
    ]
    return {
        "forecast": point,
        "period": p,
        "method": names[0] if len(names) == 1 else "weighted_ensemble",
        "weights": {k: 1 / len(names) for k in names},
        "validation_mae": {k: fmean(v) for k, v in errors.items()},
        "validation_strategy": "seasonal_fixed_v1",
        "validation_horizon": h,
        "origins": WINDOW,
        "selection": {"selected": list(names), "origins": list(offsets), "fixed": True},
        "empirical_band": [[x - w, x + w] for x, w in zip(point, widths, strict=True)],
        "fallback": None,
        "limitations": [
            "The caller fixed these rules. Twelve prior windows calibrate errors by lead. Shared history provides no independent verification or future coverage guarantee."
        ],
    }
