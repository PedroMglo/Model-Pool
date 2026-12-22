"""Experimental seasonal specialists evaluated at matching phases of past cycles."""

from fractions import Fraction

from .errors import PoolError

MEMBERS = ("last", "seasonal_naive", "seasonal_median", "level_transfer")
ALERT_MEMBERS = (*MEMBERS, "analog", "phase_peak")


def check_phase(length, period, horizon):
    if not period or horizon > period or length < 6 * period:
        raise PoolError(
            "invalid_input",
            "Phase matching needs six full cycles and a horizon <= period",
        )


def phase_batch(y, period, horizon, *, omit=(), peak=False, include_history=False):
    """Rows are independent histories. A column is one regularly spaced observation."""
    import numpy as np

    y = np.asarray(y, dtype=float)
    length = y.shape[1]
    check_phase(length, period, horizon)
    family = ("level_transfer", "analog") if peak else MEMBERS
    names = [name for name in family if name not in omit]
    if not names:
        raise PoolError("invalid_input", "No seasonal specialists")

    def blend(weights, values):
        # A convex combination cannot cross the range of its contributors, even
        # by a rounding unit. This matters when comparing to a strict threshold.
        result = (weights[:, :, None] * values).sum(axis=1)
        return np.clip(result, values.min(axis=1), values.max(axis=1))

    def candidates(end):
        # The offset is measured strictly before the origin at both phases.
        span = max(1, period // 8)
        prior = np.stack(
            [y[:, end - k * period : end - k * period + horizon] for k in range(1, 4)],
            axis=1,
        )
        level = np.median(
            y[:, end - span : end] - y[:, end - period - span : end - period], axis=1
        )
        if peak:
            # Compare only the prefix preceding this phase, never the target slice.
            span = max(1, period // 24)
            cycles = range(1, min(6, (end - span) // period) + 1)
            starts = [end - k * period for k in cycles]
            differences = np.stack(
                [y[:, end - span : end] - y[:, t - span : t] for t in starts], axis=1
            )
            distances = abs(differences).mean(axis=2)
            closest = distances.min(axis=1, keepdims=True)
            relative = np.divide(
                closest, distances, out=np.ones_like(distances), where=distances != 0
            )
            strengths = relative**2
            weights = strengths / strengths.sum(axis=1, keepdims=True)
            adjusted = np.stack([y[:, t : t + horizon] for t in starts], axis=1)
            adjusted += np.median(differences, axis=2)[:, :, None]
            forecasts = {
                "level_transfer": prior[:, 0] + level[:, None],
                "analog": blend(weights, adjusted),
            }
            return np.stack([forecasts[n] for n in names], axis=1)
        forecasts = {
            "last": np.repeat(y[:, end - 1 : end], horizon, axis=1),
            "seasonal_naive": prior[:, 0],
            "seasonal_median": np.median(prior, axis=1),
            "level_transfer": prior[:, 0] + level[:, None],
        }
        return np.stack([forecasts[n] for n in names], axis=1)

    origins = range(length - period, max(3 * period - 1, length - 9 * period), -period)
    history = []

    def residual(t):
        prediction = candidates(t)
        if include_history:
            history.append(prediction)
        return prediction - y[:, None, t : t + horizon]

    residuals = np.stack([residual(t) for t in origins], axis=2)
    losses = np.mean(abs(residuals), axis=(2, 3))
    best = losses.argmin(axis=1)
    single = np.eye(len(names))[best]
    minimum = losses.min(axis=1, keepdims=True)
    ratios = np.divide(minimum, losses, out=np.ones_like(losses), where=losses != 0)
    weights = ratios**2
    weights /= weights.sum(axis=1, keepdims=True)
    if peak:
        weights.fill(1 / len(names))
    errors = (residuals * weights[:, :, None, None]).sum(axis=1)
    team_loss = np.mean(abs(errors), axis=(1, 2))
    # Fall back to the best single predictor on ties, perfect fits or negative transfer.
    use_team = team_loss < minimum[:, 0]
    if not peak:
        weights = np.where(use_team[:, None], weights, single)
    calibrated = abs((residuals * weights[:, :, None, None]).sum(axis=1))
    widths = np.quantile(calibrated, 0.9, axis=1, method="inverted_cdf")
    forecasts = candidates(length)
    point = blend(weights, forecasts)
    return {
        "names": names,
        "origins": len(origins),
        "weights": weights,
        "losses": losses,
        "team_mae": team_loss,
        "candidates": forecasts,
        "forecast": point,
        "widths": widths,
        **(
            {"history": np.stack(history, axis=2), "offsets": list(origins)}
            if include_history
            else {}
        ),
    }


def cost_interval(scores, errors, choice):
    """Positive miss/false alarm ratios selecting the same rule on this history."""

    def priority(name):
        return scores[name]["peak_mae"], errors[name], ALERT_MEMBERS.index(name)

    lower, upper = Fraction(0), None
    include_lower = include_upper = False
    current = scores[choice]
    for name, row in scores.items():
        # Current wins when delta_fn * ratio <= saved_fp. Equal slopes
        # cannot change the winner for any positive price ratio.
        delta_fn = current["misses"] - row["misses"]
        if not delta_fn:
            continue
        cut = Fraction(row["false_alarms"] - current["false_alarms"], delta_fn)
        wins_tie = priority(choice) < priority(name)
        if delta_fn > 0:
            if upper is None or cut < upper:
                upper, include_upper = cut, wins_tie
            elif cut == upper:
                include_upper &= wins_tie
        elif cut > lower:
            lower, include_lower = cut, wins_tie
        elif cut == lower:
            include_lower &= wins_tie
    return {
        "lower": str(lower),
        "include_lower": include_lower,
        "upper": str(upper) if upper is not None else None,
        "include_upper": include_upper,
    }


def capacity_forecast(data, *, omit=(), research=False):
    """Choose one prediction rule by threshold loss on past complete horizons."""
    import numpy as np

    p, h = data["period"], data["horizon"]
    costs, capacity = data["alert_costs"], data["capacity"]
    values = np.asarray(data["values"], dtype=float)
    series = values[None, :]
    regular = phase_batch(series, p, h, include_history=True)
    peaks = phase_batch(series, p, h, peak=True, include_history=True)
    origins = regular["offsets"]
    observed = np.stack([values[t : t + h] for t in origins])
    excess = observed.max(axis=1) > capacity

    def proposals(key):
        result = dict(zip(MEMBERS, regular[key][0], strict=True))
        level, analog = peaks[key][0]
        result["analog"] = analog
        result["phase_peak"] = (level + analog) / 2
        return {
            k: v
            for k, v in result.items()
            if k not in omit
            and not (
                k == "phase_peak" and ("analog" in omit or "level_transfer" in omit)
            )
        }

    history, current = proposals("history"), proposals("candidates")
    if not history:
        raise PoolError("invalid_input", "No capacity predictors")
    scores, errors = {}, {}
    for name, predictions in history.items():
        maxima = predictions.max(axis=1)
        alarms = maxima > capacity
        fp = int((alarms & ~excess).sum())
        fn = int((~alarms & excess).sum())
        scores[name] = {
            "false_alarms": fp,
            "misses": fn,
            "loss": fp * costs["false_alarm"] + fn * costs["miss"],
            "peak_mae": float(abs(maxima - observed.max(axis=1)).mean()),
        }
        errors[name] = float(abs(predictions - observed).mean())
    choice = min(
        scores, key=lambda k: (scores[k]["loss"], scores[k]["peak_mae"], errors[k])
    )
    point = current[choice]
    widths = np.quantile(
        abs(history[choice] - observed), 0.9, axis=0, method="inverted_cdf"
    )
    return {
        "method": choice,
        "validation_strategy": "capacity_cost_v1",
        "period": p,
        "origins": len(origins),
        "validation_horizon": h,
        "validation_mae": errors,
        "weights": {"level_transfer": 0.5, "analog": 0.5}
        if choice == "phase_peak"
        else {choice: 1.0},
        "fallback": None,
        "forecast": point.tolist(),
        "empirical_band": np.stack([point - widths, point + widths], axis=1).tolist(),
        "alert_selection": {
            "costs": costs,
            "capacity": capacity,
            "origins": origins,
            "observed_excesses": int(excess.sum()),
            "miss_to_false_alarm_interval": cost_interval(scores, errors, choice),
            "candidates": scores,
            "selected": choice,
        },
        **(
            {"candidates": {k: v.tolist() for k, v in current.items()}}
            if research
            else {}
        ),
        "limitations": [
            "Selection reuses 3 to 8 matching historical windows. Costs apply once per horizon. Bands are descriptive. No future performance guarantee."
        ],
    }


def phase_forecast(data, *, omit=(), research=False):
    try:
        import numpy as np
    except ImportError as exc:
        raise PoolError("missing_dependency", "Phase matching requires NumPy") from exc
    p, h = data["period"], data["horizon"]
    peak = data["forecast_mode"] == "phase_peak"
    result = phase_batch(
        np.asarray([data["values"]], dtype=float), p, h, omit=omit, peak=peak
    )
    names = result["names"]
    weights = {
        name: w
        for name, w in zip(names, result["weights"][0].tolist(), strict=True)
        if w
    }
    point, width = result["forecast"][0], result["widths"][0]
    return {
        "method": "weighted_ensemble" if len(weights) > 1 else next(iter(weights)),
        "validation_strategy": "peak_analog_v1" if peak else "matching_phase_v1",
        "origins": result["origins"],
        "forecast": point.tolist(),
        "period": p,
        "weights": weights,
        "validation_horizon": h,
        "fallback": None,
        "validation_mae": dict(zip(names, result["losses"][0].tolist(), strict=True)),
        "team_validation_mae": float(result["team_mae"][0]),
        "empirical_band": np.stack([point - width, point + width], axis=1).tolist(),
        **(
            {
                "candidates": dict(
                    zip(names, result["candidates"][0].tolist(), strict=True)
                )
            }
            if research
            else {}
        ),
        "limitations": [
            (
                "Requires a stable cycle. Phase mode reuses validation for selection. Peak mode gives equal "
                "weight to level transfer and distance-weighted analogs. "
                "Bands use the 90th percentile of 3 to 8 absolute residuals per lead and are not calibrated probabilities."
            )
        ],
    }
