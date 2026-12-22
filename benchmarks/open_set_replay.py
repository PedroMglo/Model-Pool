"""Cross-check every open-set record pair against the installed CLI and scorer."""

import json
import subprocess
import sys
from pathlib import Path

from additional_records import RESULTS, clinc_support, missing_support
from check import HERE, digest, require
from squad_context import read

from model_pool_mcp import open_set
from model_pool_mcp.qualification import read_record

BASE = HERE.parent / "artifacts/benchmarks/experiments"


def reconcile(methods, records):
    pairs = {}
    for row in records:
        pair = pairs.setdefault(row.configuration, {})
        require(row.metric not in pair, "Duplicate method")
        pair[row.metric] = row
    require(set(pairs) == set(methods), "Missing policies")
    output = {}
    for name, pair in sorted(pairs.items()):
        known = pair["loss_per_source_10"]
        outside = pair["unsupported_false_rate"]
        paths = [BASE / (x.key + ".json") for x in (known, outside)]
        require([read_record(p) for p in paths] == [known, outside], "Ledger")
        result = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "model_pool_mcp.cli",
                    "qualification",
                    "--open-set",
                    "10",
                    *paths,
                ],
                timeout=60,
            )
        )
        score = methods[name]
        require(
            result == open_set.open_set(known, outside, 10)
            and result["pooled"]["precision"] == score["pooled_precision"]
            and result["pooled"]["coverage"] == score["pooled_coverage"]
            and result["unsupported"]["false"] == score["unsupported_false"]
            and result["loss"]["total"]
            == score["supported"]["cost"]["10"] + 10 * score["unsupported_false"],
            "Open-set reconciliation",
        )
        output[name] = result
    return output


def report():
    banking = read(RESULTS / "banking-missing.json")
    clinc = read(RESULTS / "clinc.json")["views"]["full"]["arms"]
    methods = {
        arm + "." + k: v
        for arm, row in clinc.items()
        for k, v in row["methods"].items()
    }
    reference = read(RESULTS / "banking-sensitivity.json")["methods"]
    previous = reconcile(banking["methods"], missing_support())
    for name, result in previous.items():
        require(
            result["sensitivity"]["unsupported_share_supremum_at_98"]
            == reference[name]["limit"],
            "Sensitivity",
        )
    return {
        "adapter": digest(Path(__file__)),
        "implementation": digest(Path(open_set.__file__)),
        "banking": previous,
        "clinc": reconcile(methods, clinc_support()),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(report(), allow_nan=False, indent=2, sort_keys=True))
