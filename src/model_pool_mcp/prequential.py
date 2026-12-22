"""Experimental seasonal routing from disjoint, completed forecast horizons."""

from statistics import fmean

from .errors import PoolError
from .native import require
from .seasonal import check_phase

SIMPLE = ("last", "seasonal_naive")
TEAMS = ("rolling", "phase")
WINDOW = 12
MIN_WINS = 8


def origins(length, period, horizon):
    check_phase(length, period, horizon)
    start = length - 2 * WINDOW * horizon
    if start < 6 * period:
        raise PoolError("invalid_input", "Need six cycles plus 24 forecast horizons")
    return range(start, length + 1, horizon)


def choose(errors):
    """Only escalate when average error and a majority of windows agree."""
    scores = {k: fmean(v) for k, v in errors.items()}
    control = min(SIMPLE, key=scores.get)
    wins = {
        k: sum(a < b for a, b in zip(errors[k], errors[control], strict=True))
        for k in TEAMS
        if k in errors
    }
    eligible = [k for k in wins if wins[k] >= MIN_WINS]
    return min([control, *eligible], key=scores.get), scores, wins


def predict(prefix, period, horizon, teams):
    from .statistics import _forecast

    data = {"values": prefix, "period": period, "horizon": horizon}
    points = {
        "last": [prefix[-1]] * horizon,
        "seasonal_naive": prefix[-period:][:horizon],
    }
    for mode in teams:
        row = _forecast(dict(data, forecast_mode=mode), omit=(), research=False)
        points[mode] = row["forecast"]
    return points


def select_forecast(data, *, omit, research):
    y, p, h = data["values"], data.get("period"), data["horizon"]
    offsets = origins(len(y), p, h)
    if set(omit) - set(TEAMS):
        raise PoolError("invalid_input", "Only rolling and phase can be omitted")
    teams = [k for k in TEAMS if k not in omit]
    errors = {k: [] for k in (*SIMPLE, *teams)}
    calibration = []
    for i, t in enumerate(offsets):
        points = predict(y[t - 6 * p : t], p, h, teams)
        # Decide before revealing even the first observation of this block.
        if i >= WINDOW:
            selected, scores, wins = choose({k: v[-WINDOW:] for k, v in errors.items()})
            if t == len(y):
                break
            calibration.append((t, selected, points[selected]))
        for k, path in points.items():
            errors[k].append(fmean(abs(y[t + j] - v) for j, v in enumerate(path)))

    # Nearest rank 90th percentile of the 12 realized policy errors, by lead.
    widths = [
        sorted(abs(y[t + j] - path[j]) for t, _, path in calibration)[10]
        for j in range(h)
    ]
    point = points[selected]
    return {
        "method": selected,
        "forecast": point,
        "weights": {selected: 1.0},
        "period": p,
        "validation_strategy": "prequential_v1",
        "validation_mae": scores,
        "validation_horizon": h,
        "origins": WINDOW,
        "selection": {
            "origins": [t for t, _, _ in calibration],
            "prior_choices": [name for _, name, _ in calibration],
            "wins_against_best_simple": wins,
            "minimum_wins": MIN_WINS,
            "history_per_candidate": 6 * p,
        },
        "empirical_band": [[v - w, v + w] for v, w in zip(point, widths, strict=True)],
        **({"candidates": points} if research else {}),
        "fallback": None,
        "limitations": [
            (
                "Requires regular seasonal data. Only the last six cycles feed each candidate. "
                "Bands use 12 past decisions by the same policy. They describe past errors "
                "and do not guarantee future or simultaneous coverage."
            )
        ],
    }


def validate_selection(data, result):
    trace = result["selection"]
    scores = result["validation_mae"]
    wins = trace["wins_against_best_simple"]
    offsets = origins(len(data.values), data.period, data.horizon)
    require(
        trace["origins"] == list(offsets[WINDOW:-1])
        and trace["history_per_candidate"] == 6 * data.period
        and trace["minimum_wins"] == MIN_WINS
        and len(trace["prior_choices"]) == WINDOW
        and set(trace["prior_choices"]) <= set(scores)
        and set(scores) == set(SIMPLE + TEAMS)
        and set(wins) == set(TEAMS)
        and all(0 <= v <= WINDOW for v in wins.values()),
        "invalid_output",
    )
    allowed = [*SIMPLE, *(k for k in TEAMS if wins[k] >= MIN_WINS)]
    winner = min(allowed, key=scores.get)
    require(
        result["method"] == winner
        and result["weights"] == {winner: 1.0}
        and all(
            lo <= v <= hi
            for v, (lo, hi) in zip(
                result["forecast"], result["empirical_band"], strict=True
            )
        ),
        "invalid_output",
    )
