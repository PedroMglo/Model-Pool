"""Cross-series forecasting experiment. Reuses the installed seasonal provider.

Use independent series for fitting, calibrating and evaluating. No external
model service, network access, saved estimator or access to private histories.
"""

import json
import math
import statistics
import time

from monthly_review import SHA, score, series
from sklearn.linear_model import Ridge

from model_pool_mcp.statistics import forecast

HORIZON = 18
LAGS = 36


def features(history):
    recent = history[-LAGS:]
    assert len(recent) == LAGS
    center = statistics.fmean(recent[-12:])
    scale = max(statistics.pstdev(recent), abs(center) * 0.01, 1e-8)
    return [(v - center) / scale for v in recent], center, scale


def fit(rows):
    x, y = [], []
    for _, history, _ in rows:
        # Keep the last 18 months of every fit series out of training too.
        for origin in range(LAGS, len(history) - HORIZON + 1, 3):
            values, center, scale = features(history[:origin])
            target = history[origin : origin + HORIZON]
            x.append(values)
            y.append([(v - center) / scale for v in target])
    return Ridge(alpha=10.0).fit(x, y), len(x)


def predict(model, history):
    values, center, scale = features(history)
    pooled = [float(v) * scale + center for v in model.predict([values])[0]]
    local = forecast({"values": history, "horizon": HORIZON, "period": 12})["forecast"]
    return {
        "last": [history[-1]] * HORIZON,
        "seasonal": (history[-12:] * 2)[:HORIZON],
        "installed": local,
        "pooled_ridge": pooled,
        "team": [(a + b) / 2 for a, b in zip(local, pooled, strict=True)],
    }, scale


def calibration(model, rows):
    errors = {key: [] for key in ("installed", "team", "pooled_ridge")}
    for _, history, target in rows:
        preds, scale = predict(model, history)
        for key, rows_of_errors in errors.items():
            rows_of_errors.append(
                [abs(actual - preds[key][i]) / scale for i, actual in enumerate(target)]
            )
    rank = math.ceil((len(rows) + 1) * 0.9)
    widths = {}
    for key, err in errors.items():
        widths[key] = {
            "per_month": [sorted(e)[rank - 1] for e in zip(*err, strict=True)],
            "whole_path": [sorted(map(max, err))[rank - 1]] * HORIZON,
        }
    return widths


def coverage(bands, records):
    report = {}
    for key, families in bands.items():
        report[key] = {}
        for family, widths in families.items():
            hits = [0] * HORIZON
            complete = 0
            for preds, scale, target in records:
                within = [
                    abs(actual - preds[key][i]) <= widths[i] * scale
                    for i, actual in enumerate(target)
                ]
                hits = [c + int(hit) for c, hit in zip(hits, within, strict=True)]
                complete += int(all(within))
            report[key][family] = {
                "months": sum(hits) / (len(records) * HORIZON),
                "paths": complete / len(records),
                "mean_full_width_in_scale_units": 2 * statistics.fmean(widths),
            }
    return report


def main():
    start = time.monotonic()
    dev = list(series("dev"))
    train, cal = dev[::2], dev[1::2]
    test = list(series("test"))
    assert len({k for k, _, _ in train + cal + test}) == 1428
    model, samples = fit(train)
    widths = calibration(model, cal)
    losses = []
    records = []
    opposite = 0
    for _, history, target in test:
        preds, scale = predict(model, history)
        losses.append({name: score(target, vec) for name, vec in preds.items()})
        records.append((preds, scale, target))
        for i, actual in enumerate(target):
            opposite += int(
                (actual - preds["installed"][i]) * (actual - preds["pooled_ridge"][i])
                < 0
            )
    mean = {name: statistics.fmean(d[name] for d in losses) for name in losses[0]}
    n = len(losses)
    report = {
        "source": "https://zenodo.org/records/4656298",
        "archive_sha256": SHA,
        "fit_series": len(train),
        "fit_windows": samples,
        "calibration_series": len(cal),
        "test_series": n,
        "horizon": HORIZON,
        "smape": mean,
        "team_better_than": {
            k: sum(d["team"] < d[k] for d in losses) for k in mean if k != "team"
        },
        "team_worse_than": {
            k: sum(d["team"] > d[k] for d in losses) for k in mean if k != "team"
        },
        "beats_both": sum(
            d["team"] < min(d["pooled_ridge"], d["installed"]) for d in losses
        ),
        "worse_than_both": sum(
            d["team"] > max(d["pooled_ridge"], d["installed"]) for d in losses
        ),
        "opposite_error_fraction": opposite / (n * HORIZON),
        "coverage_90": coverage(widths, records),
        "runtime_seconds": time.monotonic() - start,
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
