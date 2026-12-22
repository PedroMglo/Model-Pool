"""Reconcile Q01 against the original client inventory and unchanged phase controls."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from check import HERE, LOCK, digest, require, verify
from electricity import DATA, HORIZON
from phase_review import aggregate
from rolling_review import MODES
from summarize import interval

from model_pool_mcp import seasonal, statistics

# The recorded run used dict(...) instead of a literal for the forecast input.
FIRST_REPLAY = "ead370aa3028a1a0acbf6c52daed0ec8578c3bd5c92b3801e2797bbd16eaf5a4"


def reconcile(folder):
    verify()
    receipt = json.loads((folder / "receipt.json").read_text())
    require(
        folder.name
        == hashlib.sha256(json.dumps(receipt, sort_keys=True).encode()).hexdigest(),
        "Receipt changed",
    )
    require(
        receipt["lock"] == LOCK
        and receipt["inventory"] == digest(HERE / "uci-files.json")
        and receipt["loader"] == digest(HERE / "electricity.py")
        and receipt["metrics"] == digest(HERE / "phase_review.py")
        and receipt["evaluator"] in {FIRST_REPLAY, digest(HERE / "rolling_review.py")}
        and receipt["sources"]
        == {m.__name__: digest(Path(m.__file__)) for m in (statistics, seasonal)},
        "Unexpected evaluator",
    )
    inventory = json.loads((HERE / "uci-files.json").read_text())
    previous = json.loads((HERE / "results/quantitative.json").read_text())
    report = {"receipt": receipt, "summary_sha256": digest(Path(__file__))}
    for split in ("dev", "evaluation"):
        baseline = previous[split]
        cohort = inventory["splits"][split]
        require(cohort["sha256"] == digest(DATA / f"{split}.npy"), "Source changed")
        names = sorted(
            set(cohort["clients"]) - set(baseline["excluded_no_calibration"])
        )
        paths = [folder / f"{split}-{name}.json" for name in names]
        require(
            len(names) == baseline["eligible"]
            and set(paths) == set(folder.glob(f"{split}-*.json")),
            "Incomplete cohort",
        )
        clients = [json.loads(path.read_text()) for path in paths]
        require(
            all(c["origins"] == len(c["rolling_ms"]) == 1460 for c in clients),
            "Missing origins",
        )
        rows = [c["modes"] for c in clients]
        data = {
            "clients": len(cohort["clients"]),
            "eligible": len(names),
            "origins": 1460 * len(names),
            "excluded_no_calibration": baseline["excluded_no_calibration"],
            "client_reports_sha256": hashlib.sha256(
                "".join(map(digest, paths)).encode()
            ).hexdigest(),
        }
        for name in ("point", "upper"):
            results = [{k: v[name] for k, v in row.items()} for row in rows]
            data[name] = aggregate(results)
            data[name + "_minus_rolling_95"] = {
                mode: {
                    metric: interval(results, metric, mode, "rolling")
                    for metric in (
                        ("f1", "peak_mae", "mae") if name == "point" else ("f1",)
                    )
                }
                for mode in MODES[1:]
            }
        for mode in MODES[1:]:
            for key in ("fp", "fn", "tp", "peak_mae_kw", "mae_kw"):
                require(
                    np.isclose(
                        data["point"][mode][key],
                        baseline["summary"][mode][key],
                        rtol=1e-12,
                        atol=1e-10,
                    ),
                    "Phase drift",
                )
        data["coverage"] = {
            mode: sum(row[mode]["covered"] for row in rows)
            / (data["origins"] * HORIZON)
            for mode in MODES
        }
        data["versus_rolling"] = {
            mode: {
                key: sum(row[mode][key] for row in rows)
                for key in ("corrected", "introduced", "shared_errors")
            }
            for mode in MODES[1:]
        }
        for mode, counts in data["versus_rolling"].items():
            for method, key in (("rolling", "corrected"), (mode, "introduced")):
                require(
                    counts[key] + counts["shared_errors"]
                    == data["point"][method]["fp"] + data["point"][method]["fn"],
                    "Paired count mismatch",
                )
        ms = np.concatenate([c["rolling_ms"] for c in clients])
        data["rolling_component"] = {
            "p50_ms": float(np.median(ms)),
            "p95_ms": float(np.quantile(ms, 0.95)),
            "total_ms": float(ms.sum()),
            "worker_peak_kib": max(c["worker_peak_kib"] for c in clients),
        }
        report[split] = data
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(reconcile(parser.parse_args().folder), indent=2, allow_nan=False))
