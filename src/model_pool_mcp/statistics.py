"""Small sample baselines for regularly spaced series and Bernoulli observations."""

from .errors import PoolError


def posterior(values):
    from scipy.stats import beta

    if not values or any(x not in (0, 1) for x in values):
        raise PoolError("invalid_input", "Expected binary observations")
    a = 1 + sum(values)
    b = 1 + len(values) - sum(values)
    return {
        "mean": a / (a + b),
        "interval_95": beta.ppf([0.025, 0.975], a, b).tolist(),
        "alpha": a,
        "beta": b,
        "limitations": [
            "Uniform Beta(1,1) prior. Assumes iid trials at constant probability."
        ],
    }


def _trend(history, horizon):
    """Least squares on an equally spaced index, centred before fitting."""
    from statistics import fmean

    size = len(history)
    middle = (size - 1) / 2
    mean = fmean(history)
    covariance = sum((i - middle) * (v - mean) for i, v in enumerate(history))
    slope = covariance / (size * (size**2 - 1) / 12)
    return [mean + slope * (size + step - middle) for step in range(horizon)]


def _seasonal_level(history, horizon, period):
    """Average centred seasonal effects over the last three complete cycles."""
    from statistics import fmean

    cycles = [
        history[-i * period : len(history) - (i - 1) * period] for i in range(1, 4)
    ]
    level = fmean(cycles[0])
    shift = level - fmean(history[-3 * period :])
    return [
        shift + fmean(cycle[step % period] for cycle in cycles)
        for step in range(horizon)
    ]


def forecast(data, *, omit=(), research=False):
    result = _forecast(data, omit=omit, research=research)
    bounds = data.get("scenario_bounds")
    if bounds is None:
        return result
    lower, upper = bounds
    if lower is not None and upper is not None and lower > upper:
        raise PoolError("invalid_input", "Inverted scenario bounds")

    def project(x):
        if lower is not None and x < lower:
            return lower
        if upper is not None and x > upper:
            return upper
        return x

    # Do not train on a hypothetical range or present a transformed band
    # as a new calibration. The unconditional estimate stays intact.
    adjusted = [project(x) for x in result["forecast"]]
    result["scenario"] = {
        "source": "inputs.scenario_bounds",
        "verified": False,
        "bounds": bounds,
        "forecast": adjusted,
        "changed_steps": [
            i
            for i, (before, after) in enumerate(
                zip(result["forecast"], adjusted, strict=True), 1
            )
            if before != after
        ],
    }
    result["limitations"] = [
        *result["limitations"],
        "Scenario bounds are unverified assumptions. Historical errors and bands apply only to the baseline.",
    ]
    return result


def _forecast(data, *, omit, research):
    if data.get("forecast_mode") == "seasonal_fixed":
        from .seasonal_pairs import fixed

        if omit:
            raise PoolError("invalid_input", "Specify the retained rules directly")
        return fixed(data)
    if data.get("forecast_mode") in ("seasonal_single", "seasonal_pair"):
        from .seasonal_pairs import select

        return select(data, omit=omit, research=research)
    if data.get("forecast_mode") == "prequential":
        from .prequential import select_forecast

        return select_forecast(data, omit=omit, research=research)
    if data.get("forecast_mode") == "capacity_alert":
        from .alerts import capacity_alert

        if omit or research:
            raise PoolError(
                "invalid_input", "Use alert_selection for the individual rules"
            )
        return capacity_alert(data)
    if data.get("forecast_mode") == "capacity_cost":
        from .seasonal import capacity_forecast

        return capacity_forecast(data, omit=omit, research=research)
    if data.get("forecast_mode") in ("phase", "phase_peak"):
        from .seasonal import phase_forecast

        return phase_forecast(data, omit=omit, research=research)

    from statistics import fmean

    y = data["values"]
    if len(y) < 5:
        raise PoolError("invalid_input", "At least five regularly spaced observations")
    period, horizon = data.get("period"), data["horizon"]
    if period and len(y) < 3 * period:
        raise PoolError("invalid_input", "Supply at least three seasonal cycles")
    predictors = {"last": lambda history, n: [history[-1]] * n}
    if period:
        predictors["seasonal_naive"] = lambda history, n: [
            history[-period + i % period] for i in range(n)
        ]
    if data.get("forecast_mode") != "local":
        predictors["linear_trend"] = _trend
    minimum = max(3, 2 * (period or 1))
    if period and len(y) >= 4 * period:
        minimum = 3 * period
        predictors["seasonal_level"] = lambda history, n: _seasonal_level(
            history, n, period
        )
    if len(y) >= 32:
        minimum = max(minimum, 20)
        predictors["recent_trend"] = lambda history, n: _trend(history[-20:], n)
        predictors["recent_mean"] = lambda history, n: [fmean(history[-5:])] * n
    for method in omit:
        predictors.pop(method, None)
    # Compare like horizons over the same origins. Only complete windows count.
    validation_steps = min(horizon, max(1, (len(y) - minimum) // 2))
    stop = len(y) - validation_steps + 1
    origins = range(max(minimum, stop - 32), stop)
    mae = {}
    predictions = {}
    for name, predict in predictors.items():
        errors = []
        predictions[name] = []
        for i in origins:
            estimate = predict(y[:i], validation_steps)
            predictions[name].extend(estimate)
            errors.extend(abs(v - y[i + j]) for j, v in enumerate(estimate))
        mae[name] = fmean(errors)
    choice = min(mae, key=mae.get)
    weights = {choice: 1.0}
    # Avoid an abrupt switch to a single noisy winner when seasonal
    # forecasts have similar validation error. Keep exact fits unchanged.
    if (
        period
        and "seasonal_level" in predictors
        and mae[choice] > 0
        and len(origins) >= 8
    ):
        relative = {name: (mae[choice] / error) ** 2 for name, error in mae.items()}
        total = sum(relative.values())
        weights = {name: w / total for name, w in relative.items()}
        choice = "weighted_ensemble"
        actual = [y[i + j] for i in origins for j in range(validation_steps)]
        mae[choice] = fmean(
            abs(
                value
                - sum(weight * predictions[name][j] for name, weight in weights.items())
            )
            for j, value in enumerate(actual)
        )
    projections = {name: predictors[name](y, horizon) for name in weights}
    prediction = [
        sum(weights[k] * projections[k][i] for k in weights) for i in range(horizon)
    ]
    # Empirical absolute residuals by lead, from complete rolling windows only.
    import math

    residuals = [
        sorted(
            abs(
                y[i + j]
                - sum(
                    w * predictions[name][k * validation_steps + j]
                    for name, w in weights.items()
                )
            )
            for k, i in enumerate(origins)
        )
        for j in range(validation_steps)
    ]
    widths = [errors[math.ceil(0.9 * len(errors)) - 1] for errors in residuals]
    return {
        "empirical_band": [
            [
                v - widths[min(i, validation_steps - 1)],
                v + widths[min(i, validation_steps - 1)],
            ]
            for i, v in enumerate(prediction)
        ],
        **(
            {"candidates": {k: p(y, horizon) for k, p in predictors.items()}}
            if research
            else {}
        ),
        "method": choice,
        "forecast": prediction,
        "weights": weights,
        "period": period,
        "validation_mae": mae,
        "origins": len(origins),
        "validation_horizon": validation_steps,
        "fallback": None,
        "limitations": [
            "Assumes equally spaced observations in input order. Overlapping validation windows are not independent. Selection error is optimistic. Bands use the 90th percentile of absolute validation errors, reusing the last measured lead beyond the validation horizon."
        ],
    }


def capacity_plan(result, capacity):
    if capacity is None:
        raise PoolError("missing_inputs", "Supply a numeric capacity")
    headroom = [capacity - v for v in result["forecast"]]
    plan = {
        "capacity": capacity,
        "headroom": headroom,
        "exceeded_steps": [i + 1 for i, v in enumerate(headroom) if v < 0],
        "possible_excess_steps": [
            i + 1
            for i, (_, upper) in enumerate(result["empirical_band"])
            if upper > capacity
        ],
        "limitations": result["limitations"]
        + ["One-based steps. Historical errors do not guarantee future coverage."],
    }
    if "alert_selection" in result:
        plan["alert_selection"] = result["alert_selection"]
    if "scenario" in result:
        scenario = result["scenario"]
        slack = [capacity - v for v in scenario["forecast"]]
        plan["scenario"] = {
            **scenario,
            "headroom": slack,
            "exceeded_steps": [i for i, v in enumerate(slack, 1) if v < 0],
        }
    return plan
