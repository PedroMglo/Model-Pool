"""Audit changes in already sealed capacity decisions. Never refit or forecast."""

import json
from collections import Counter
from pathlib import Path

from appliances import CASES, COSTS, PLAN, WORK, load
from check import HERE, digest, require


def audit():
    report = HERE / "results/q01-appliances.json"
    original = json.loads(report.read_text())
    path = WORK / "sealed.json"
    require(digest(path) == original["sealed"], "Seal")
    manifest = json.loads(path.read_text())
    require(manifest["plan"] == digest(PLAN), "Plan")
    grid, cap = load()
    observed = Counter()
    changed = {}
    for i in CASES:
        case = WORK / f"{i}.json"
        require(manifest["hashes"][case.name] == digest(case), "Prediction")
        rows = json.loads(case.read_text())["rows"]
        previous = sum(
            int(max(grid[i - lag : i - lag + 12]) > cap) for lag in (48, 96, 144, 192)
        )
        observed[previous] += 1
        for a, b in (("cost_1", "cost_5"), ("cost_5", "cost_20")):
            require(a in COSTS and b in COSTS, "Mode")
            pair = changed.setdefault(a + "_to_" + b, Counter())
            pair["choice"] += int(rows[a]["method"] != rows[b]["method"])
            pair["point"] += int(rows[a]["point"] != rows[b]["point"])
            pair["alarm"] += int(rows[a]["alarm"] != rows[b]["alarm"])
            pair["band"] += int(rows[a]["band"] != rows[b]["band"])
    return {
        "adapter": digest(Path(__file__)),
        "original": digest(report),
        "n": len(CASES),
        "validation_excesses": dict(sorted(observed.items())),
        "changes": changed,
        "scope": "Post hoc. Four past horizons per decision. Input history and sealed predictions only.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
