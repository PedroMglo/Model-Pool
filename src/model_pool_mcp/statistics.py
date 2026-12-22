"""Small sample baselines for regularly spaced series and Bernoulli observations."""

from .contracts import PoolError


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
        "limitations": ["Uniform Beta(1,1) prior. Assumes iid trials at constant probability."],
    }


def forecast(data):
    import numpy as np

    y = np.asarray(data["values"], dtype=float)
    if len(y) < 5:
        raise PoolError("invalid_input", "At least five regularly spaced observations")
    period = data.get("period")
    if period and len(y) < 3 * period:
        raise PoolError("invalid_input", "Supply at least three seasonal cycles")
    predictors = {"last": lambda history, n: np.repeat(history[-1], n)}
    if period:
        predictors["seasonal_naive"] = lambda history, n: np.resize(history[-period:], n)
    try:
        from sklearn.linear_model import LinearRegression
    except ImportError:
        fallback = "sklearn unavailable"
    else:
        fallback = None

        def trend(history, n):
            x = np.arange(len(history)).reshape(-1, 1)
            return (
                LinearRegression()
                .fit(x, history)
                .predict(np.arange(len(history), len(history) + n).reshape(-1, 1))
            )

        predictors["linear_trend"] = trend
    start = max(3, 2 * (period or 1), len(y) - 32)
    mae = {
        name: float(np.mean([abs(fn(y[:i], 1)[0] - y[i]) for i in range(start, len(y))]))
        for name, fn in predictors.items()
    }
    choice = min(mae, key=mae.get)
    return {
        "method": choice,
        "forecast": predictors[choice](y, data["horizon"]).tolist(),
        "validation_mae": mae,
        "origins": len(y) - start,
        "fallback": fallback,
        "limitations": [
            "Rolling one-step selection error is optimistic. Validate multi-step forecasts on future data."
        ],
    }
