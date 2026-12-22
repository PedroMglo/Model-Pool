"""Score immutable household forecasts without emitting power values or timestamps."""

import json
import math
from statistics import median

import household as data
import numpy as np
from check import digest, require


def alarms(pred, truth):
    tp = int((pred & truth).sum())
    fp = int((pred & ~truth).sum())
    fn = int((~pred & truth).sum())
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": len(pred) - tp - fp - fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
        "cost": {str(w): fp + w * fn for w in (1, 5, 20)},
    }


def summary(records):
    actual = np.array([y for _, y, _ in records])
    limits = np.array([cap for cap, _, _ in records])
    truth = actual.max(axis=1) > limits
    lead = (np.argmax(actual > limits[:, None], axis=1) + 1) * 15
    results = {}
    preds = {}
    names = list(records[0][2]["rows"])
    for k in names:
        rows = [r["rows"][k] for _, _, r in records]
        point = np.array([r["point"] for r in rows])
        flag = np.array([r["alarm"] for r in rows])
        require(
            np.array_equal(flag, point.max(axis=1) > limits), "Independent threshold"
        )
        preds[k] = flag
        hits = flag & truth
        seconds = sorted(r["seconds"] for r in rows)
        report = {
            "point": alarms(flag, truth),
            "lead_minutes": float(lead[hits].mean()) if hits.any() else None,
            "mae": float(abs(point - actual).mean()),
            "peak_mae": float(abs(point.max(axis=1) - actual.max(axis=1)).mean()),
            "seconds": sum(seconds),
            "p50": median(seconds),
            "p95": seconds[math.ceil(0.95 * len(rows)) - 1],
            "first_seconds": rows[0]["seconds"],
        }
        if k in data.MODES:
            bands = np.array([r["band"] for r in rows])
            audited = [r["parity"] for r in rows if r["parity"]]
            report.update(
                band=alarms(bands[:, :, 1].max(axis=1) > limits, truth),
                coverage=float(
                    ((bands[:, :, 0] <= actual) & (actual <= bands[:, :, 1])).mean()
                ),
                audits=len(audited),
                parity=np.array(audited).sum(axis=0).tolist(),
                traced=len(rows),
                peak_kib=max(r["peak"] for r in rows),
            )
        results[k] = report
    comparisons = {}
    for team in data.MODES:
        comparisons[team] = {}
        correct = preds[team] == truth
        for other in names:
            if other == team:
                continue
            base = preds[other] == truth
            comparisons[team][other] = {
                "corrected": int((correct & ~base).sum()),
                "introduced": int((~correct & base).sum()),
                "shared_errors": int((~correct & ~base).sum()),
                "additional_hits": int((correct & ~base & truth).sum()),
                "lost_hits": int((~correct & base & truth).sum()),
            }
    return {
        "n": len(records),
        "excess": int(truth.sum()),
        "max_case_seconds": max(r["elapsed"] for _, _, r in records),
        "methods": results,
        "versus": comparisons,
    }


def score():
    grid, stats = data.load()
    folder = data.WORK
    pin = json.loads((folder / "receipt.json").read_text())
    path = folder / "sealed.json"
    manifest = json.loads(path.read_text())
    hashes = manifest["hashes"]
    require(
        pin == data.pin(grid, stats)
        and all(digest(folder / k) == v for k, v in hashes.items()),
        "Seal",
    )
    trials = {}
    all_rows = []
    for year in data.YEARS:
        _, cap, cases = data.partition(grid, year)
        rows = [
            (cap, grid[i : i + 24], json.loads((folder / f"{i}.json").read_text()))
            for i in cases
        ]
        require(all(f"{i}.json" in hashes for i in cases), "Missing")
        trials[str(year)] = summary(rows)
        all_rows.extend(rows)
    require(len(hashes) == len(all_rows), "Scope")
    return {
        "receipt": pin,
        "sealed": digest(path),
        "setup": manifest["setup"],
        "years": trials,
        "pooled": summary(all_rows),
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
