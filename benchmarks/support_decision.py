"""Cross-check the installed CLI's review choice against the measured decision table."""

import json
import subprocess
import sys
from pathlib import Path

from check import HERE, digest, require
from clinc_transfer import group
from delivery import tree
from disconnected_trial import network
from squad_context import read
from support_records import SOURCE, records
from support_transfer import DELIVERY, SETS

import model_pool_mcp


def compare():
    isolated = network()
    installed = Path(model_pool_mcp.__file__).parent
    require(
        installed.is_relative_to(Path(sys.prefix))
        and tree(installed) == read(DELIVERY)["package"],
        "Install",
    )
    folder = HERE.parent / "artifacts/benchmarks/experiments"
    pairs = group(records())
    summary = {}
    limits = {"error_cost": 10, "minimum_coverage": 0.30}
    for site in SETS:
        options = {
            name: pair for name, pair in pairs.items() if name.startswith(site + "-")
        }
        paths = [
            folder / f"{row.key}.json" for pair in options.values() for row in pair
        ]
        out = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "model_pool_mcp.cli",
                    "qualification",
                    "--review",
                    json.dumps(limits),
                    *paths,
                ],
                timeout=30,
            )
        )
        require(
            out["mode"] == "offline_only"
            and out["promotion"] is False
            and set(out["options"]) == set(options),
            "CLI",
        )
        measured = read(SOURCE)["results"]
        passing = []
        for name, option in out["options"].items():
            rule, method = name.split(".")
            q = measured[rule]["views"]["all"]["quality"][method]
            require(
                q["passes"] is (not option["issues"])
                and q["precision"] == option["pooled"]["precision"]
                and q["coverage"] == option["pooled"]["coverage"]
                and q["loss"]["10"] == option["loss"],
                "Recount",
            )
            if q["passes"]:
                passing.append((q["loss"]["10"], q["errors"], -q["correct"], name))
        require(out["choice"] == (min(passing)[-1] if passing else None), "Choice")
        summary[site] = {
            "choice": out["choice"],
            "reason": out["reason"],
            "withhold_loss": out["withhold_loss"],
            "issues": {name: r["issues"] for name, r in out["options"].items()},
        }
    require(network() == isolated, "Isolation")
    return {
        "adapter": digest(Path(__file__)),
        "source": digest(SOURCE),
        "delivery": digest(DELIVERY),
        "limits": limits,
        "review": summary,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2, sort_keys=True))
