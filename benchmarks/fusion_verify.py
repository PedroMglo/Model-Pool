"""Audit local experimental inputs and paired measurements for both crossovers."""

import json
import math
from pathlib import Path

import fusion_contention
import fusion_transfer
from check import HERE, digest, require
from squad_context import read


def review(pin, report, provider):
    runs = report["runs"]
    require(
        [r["native"] for r in runs] == pin["order"]
        and pin["order"] in ([False, True, True, False], [True, False, False, True])
        and len({r["load"] for r in runs}) == 1
        and not report["promotion"],
        "Sequence",
    )
    blocks = math.ceil(pin["count"] / pin["batch"])
    for row in runs:
        require(
            row["denials"] == 2
            and row["worker_peak_kib"] > 0
            and 0 < row["seconds"] <= pin["seconds_per_run"]
            and len(set(row["engines"])) == 2,
            "Admission",
        )
        for key in ("first", "fusion", "embedding"):
            times = row[key]
            require(
                times["n"] == (pin["count"] if key == "fusion" else blocks)
                and 0 < times["p50"] <= times["p95"] <= times["max"] <= row["seconds"],
                "Measurements",
            )
    require(
        runs[0]["engines"] == runs[3]["engines"]
        and runs[1]["engines"] == runs[2]["engines"]
        and runs[1]["engines"] != runs[0]["engines"],
        "Profile drift",
    )
    comparisons = []
    for i in (0, 2):
        a, b = sorted(runs[i : i + 2], key=lambda r: r["native"])
        comparisons.append(
            {
                "seconds_saved": a["seconds"] - b["seconds"],
                "first_p95_saved": a["first"]["p95"] - b["first"]["p95"],
                provider + "_p95_change": b["embedding"]["p95"] - a["embedding"]["p95"],
            }
        )
    require(
        comparisons == report["pairs"]
        and report["signal"]
        == all(
            r["first_p95_saved"] > 0 and r["seconds_saved"] > 0 for r in comparisons
        ),
        "Savings",
    )
    return {
        "fusions": pin["count"] * len(runs),
        "loads": blocks * len(runs),
        "rejections": sum(r["denials"] for r in runs),
        "signal": report["signal"],
    }


def verify():
    receipt = read(HERE / "results/delivery-parallelrank.json")
    stats = {}
    for provider, name, trial, inputs in (
        ("e5", "contention", fusion_contention, fusion_contention.cases),
        ("minilm", "transfer", fusion_transfer, fusion_transfer.requests),
    ):
        pin = read(trial.PLAN)
        report_file = HERE / f"results/fusion-{name}.json"
        data = read(report_file)
        require(
            data["plan"] == digest(trial.PLAN)
            and pin == trial.plan(inputs())
            and pin["wheel"] == receipt["archive"]
            and pin["installation"] == receipt["installation"],
            "Trial inputs",
        )
        stats[provider] = {
            **review(pin, data, provider),
            "receipt": digest(report_file),
        }
    return {
        "adapter": digest(Path(__file__)),
        "checks": stats,
        "scope": "Receipt consistency and local inputs. Timings are observations. No performance guarantee or default change.",
    }


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True, allow_nan=False, indent=2))
