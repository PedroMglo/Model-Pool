"""Experimental, retrospective scoring of transitions in ordered observations."""


def temporal_anomalies(rows):
    import numpy as np

    if len(rows) < 32:
        from .errors import PoolError

        raise PoolError(
            "invalid_input", "Temporal scoring requires 32 ordered observations"
        )
    data = np.asarray(rows, dtype=float)
    scale = np.ptp(data, axis=0)
    normalized = (data - np.min(data, axis=0)) / np.where(scale > 0, scale, 1)
    span = min(12, len(data) // 8)

    def errors(series):
        # Predict each held-out point from the continuations of similar contexts.
        # Neither the target nor its context can occur inside its reference block.
        contexts = np.lib.stride_tricks.sliding_window_view(series, span + 1, axis=0)
        features = contexts[:, :, :-1].reshape(len(contexts), -1)
        squared = np.square(features).sum(axis=1)
        distances = squared[:, None] + squared[None, :] - 2 * (features @ features.T)
        indices = np.arange(len(contexts))
        distances[np.abs(indices[:, None] - indices[None, :]) <= span] = np.inf
        neighbors = np.argsort(distances, axis=1, kind="stable")[:, :3]
        predictions = np.median(series[span:][neighbors], axis=1)
        result = np.full_like(series, np.inf)
        result[span:] = abs(series[span:] - predictions)
        return result

    forward = errors(normalized)
    reverse = errors(normalized[::-1])[::-1]
    # Require surprise in both directions when both are observable. A spike
    # should not flag a whole sequence of otherwise normal observations.
    residual = np.minimum(forward, reverse)
    center = np.median(residual, axis=0)
    mad = np.median(abs(residual - center), axis=0)
    standard = (residual - center) / np.maximum(1.4826 * mad, 1e-6)
    surprise = standard.max(axis=1)
    scores = 6.0 - surprise
    anomalies = np.flatnonzero(scores < 0)
    return {
        "method": "bidirectional_analogs_v1",
        "context": span,
        "anomalies": anomalies.tolist(),
        "scores": scores.tolist(),
        "channels": standard[anomalies].argmax(axis=1).tolist(),
        "limitations": [
            "Retrospective only. Uses observations on both sides and assumes recurring patterns.",
            "Negative scores flag large residuals. The threshold is heuristic, not a probability.",
            "The first and last context lengths have only one observable direction.",
        ],
    }
