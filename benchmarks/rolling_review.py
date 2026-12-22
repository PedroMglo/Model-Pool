"""Paired Q01 component replay on every eligible origin, using the shipped predictors."""

import hashlib
import json
import resource
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from check import HERE, LOCK, digest, require, verify
from electricity import DATA, HORIZON, PAST, PERIOD, clients
from phase_review import metrics

from model_pool_mcp import seasonal, statistics
from model_pool_mcp.policy import fingerprint

MODES = ("rolling", "phase", "phase_peak")
JOBS = 8
CASE_SECONDS = 30


def evaluate(series, capacity):
    windows = np.lib.stride_tricks.sliding_window_view(series, PAST + HORIZON)[
        ::HORIZON
    ]
    x, y = windows[:, :PAST], windows[:, PAST:]
    predictions = {}
    timings = []
    values, bands = [], []
    for history in x:
        start = time.perf_counter()
        result = statistics.forecast(
            {"values": history.tolist(), "period": PERIOD, "horizon": HORIZON}
        )
        timings.append(time.perf_counter() - start)
        values.append(result["forecast"])
        bands.append(result["empirical_band"])
    predictions["rolling"] = (np.array(values), *np.moveaxis(np.array(bands), 2, 0))
    start = time.perf_counter()
    for mode in MODES[1:]:
        result = seasonal.phase_batch(x, PERIOD, HORIZON, peak=mode == "phase_peak")
        point, width = result["forecast"], result["widths"]
        predictions[mode] = point, point - width, point + width
    # Charge both whole batches to every case as a conservative bound.
    require(max(timings) + time.perf_counter() - start <= CASE_SECONDS, "Budget")
    truth = y.max(axis=1) > capacity
    control = predictions["rolling"][0].max(axis=1) > capacity
    rows = {}
    for mode, (point, lower, upper) in predictions.items():
        alerts = point.max(axis=1) > capacity
        rows[mode] = {
            "point": metrics(point, y, capacity),
            "upper": metrics(upper, y, capacity),
            "covered": int(((lower <= y) & (y <= upper)).sum()),
            "corrected": int(((alerts == truth) & (control != truth)).sum()),
            "introduced": int(((alerts != truth) & (control == truth)).sum()),
            "shared_errors": int(((alerts != truth) & (control != truth)).sum()),
        }
    return {
        "origins": len(x),
        "modes": rows,
        "rolling_ms": np.multiply(timings, 1000).tolist(),
        "worker_peak_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    }


def run():
    verify()
    receipt = {
        "lock": LOCK,
        "engine": fingerprint(),
        "workers": JOBS,
        "seconds_per_case": CASE_SECONDS,
        "evaluator": digest(Path(__file__)),
        "inventory": digest(HERE / "uci-files.json"),
        "loader": digest(HERE / "electricity.py"),
        "metrics": digest(HERE / "phase_review.py"),
        "sources": {
            m.__name__: digest(Path(m.__file__)) for m in (statistics, seasonal)
        },
    }
    folder = (
        DATA / hashlib.sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest()
    )
    folder.mkdir(exist_ok=True)
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2))
    print(folder, flush=True)
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        for split in ("dev", "evaluation"):
            pending = {}
            for name, cap, x, y in clients(split):
                path = folder / f"{split}-{name}.json"
                if cap is None or path.exists():
                    continue
                pending[
                    pool.submit(evaluate, np.concatenate((x[0], y.ravel())), cap)
                ] = path
            for i, future in enumerate(as_completed(pending), 1):
                path = pending[future]
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(future.result(), allow_nan=False))
                temp.replace(path)
                if i % 10 == 0 or i == len(pending):
                    print(split, i, len(pending), flush=True)


if __name__ == "__main__":
    run()
