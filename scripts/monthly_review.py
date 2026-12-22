"""Offline forecast comparison using the M3 monthly series and 18-step holdout."""

import argparse
import hashlib
import json
import statistics
import zipfile
from pathlib import Path

from model_pool_mcp.statistics import forecast

SOURCE = Path(__file__).resolve().parents[1] / "artifacts/m3_monthly_dataset.zip"
SHA = "80b0c1c92b6273f12d346256d3ee29489a7b081823430ad8b3a1cc01e06ccafd"


def series(split):
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SHA:
        raise ValueError("Unexpected M3 archive")
    with zipfile.ZipFile(SOURCE) as archive:
        lines = archive.read("m3_monthly_dataset.tsf").decode("latin-1").splitlines()
    rows = lines[lines.index("@data") + 1 :]
    assert len(rows) == 1428
    for i, line in enumerate(rows):
        if (i % 5 == 0) != (split == "dev"):
            continue
        key, _, values = line.split(":")
        data = [float(x) for x in values.split(",")]
        yield key, data[:-18], data[-18:]


def score(target, pred):
    assert len(pred) == len(target) == 18
    return statistics.fmean(
        200 * abs(x - y) / (abs(x) + abs(y)) if x or y else 0
        for x, y in zip(target, pred)
    )


def run(split):
    results = []
    for key, train, target in series(split):
        out = forecast({"values": train, "period": 12, "horizon": 18})
        results.append(
            {
                "id": key,
                "method": out["method"],
                "selected": score(target, out["forecast"]),
                "last": score(target, [train[-1]] * 18),
                "seasonal": score(target, (train[-12:] * 2)[:18]),
            }
        )
    report = {
        k: statistics.fmean(r[k] for r in results)
        for k in ("selected", "last", "seasonal")
    }
    report["better_than_last"] = sum(r["selected"] < r["last"] for r in results)
    print(
        json.dumps(
            {"split": split, "n": len(results), "smape": report, "cases": results}
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=["dev", "test"])
    run(parser.parse_args().split)
