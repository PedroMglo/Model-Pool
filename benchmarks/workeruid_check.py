"""Cross-check isolated worker responses, unchanged scores and installed package."""

import argparse
import json
from pathlib import Path

from check import HERE, digest, require, verify
from delivery import read
from textscan_check import RESULTS, verify_package

MATRIX = RESULTS / "reuse-workeruid.json"
SOURCE = RESULTS / "source-workeruid.json"
PREVIOUS = RESULTS / "source-linproof.json"
REPORT = RESULTS / "uid-trial.json"


def check(wheel=None):
    verify()
    trial = read(REPORT)
    require(trial["adapter"] == digest(HERE / "uid_trial.py"), "Adapter")
    rows = trial["results"]
    candidates = {
        "linproof": read(PREVIOUS)["wheel"],
        "workeruid": read(MATRIX)["wheel"],
    }
    require(
        set(rows)
        == {
            tag + "-" + mode for tag in candidates for mode in ("anonymous", "numeric")
        },
        "Trial coverage",
    )
    for key, row in rows.items():
        require(
            set(row) == {"numeric", "protocol", "outcomes", "wheel"}, "Trial fields"
        )
        tag, mode = key.split("-")
        require(
            row["wheel"] == candidates[tag]
            and row["numeric"] is (mode == "numeric")
            and row["protocol"] == "2025-11-25",
            "Trial identity",
        )
        require(set(row["outcomes"]) == {"pt", "en"}, "Both languages")
        for lang, out in row["outcomes"].items():
            if key == "linproof-anonymous":
                require(
                    out == {"code": "inference_failure", "status": "error"},
                    "Expected baseline failure",
                )
            else:
                require(
                    out["status"] == "ok"
                    and out["count"] >= 1
                    and len(out["digest"]) == 64
                    and out["revision"] == "443d26d654e0324125a96bebd8e796c14ff2efe6"
                    and out == rows["linproof-numeric"]["outcomes"][lang],
                    "Changed outputs",
                )
    return verify_package(
        wheel, MATRIX, PREVIOUS, "2025-11-25", 671, ["worker.py"], evaluation_tests=979
    ) | {
        "checker": digest(Path(__file__)),
        "adapter": trial["adapter"],
        "paired": digest(REPORT),
        "scope_uid": "Two input languages, MCP stdio, without passwd lookup, with or without a numeric USER. Synthetic compatibility probe only.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    require(not args.create or args.wheel, "Expected candidate wheel")
    report = check(args.wheel)
    if args.create:
        print(json.dumps(report, indent=2))
    else:
        require(report == read(SOURCE), "Receipt changed")
        print("Verified", report["wheel"])
