"""Cross-check production CLI proposals without applying them to inference."""

import json
from pathlib import Path

import audited_pairs as t
import audited_records
import stress_choice
from check import HERE, digest, require
from disconnected_trial import network

from model_pool_mcp.qualification import SelectionLimits, select, select_with_stress

OUTPUT = HERE / "results/audited-selection.json"
LIMITS = {"minimum_coverage": 0.5, "score_limit": 0.5}


def inputs():
    rows = [r for r in audited_records.records() if r.scope.channel == "ask"]
    return rows, [r for r in rows if r.scope.split == "evaluation"]


def report():
    pin = t.read(t.PLAN)
    t.prior.check_install(t.prior.WHEEL, pin["wheel"])
    require(network() == pin["network"], "Network")
    rows, base = inputs()
    limits = SelectionLimits(**LIMITS)
    normal = stress_choice.invoke("--select", [r.key for r in base], LIMITS)
    tested = stress_choice.invoke("--stress", [r.key for r in rows], LIMITS)
    require(
        normal == select(base, limits)
        and tested == select_with_stress(rows, limits)
        and tested["evaluation_choice"] == normal["choice"]
        and tested["promotion"] is False,
        "CLI mismatch",
    )
    return {
        "script": digest(Path(__file__)),
        "plan": digest(t.PLAN),
        "records": digest(HERE / "audited_records.py"),
        "data": digest(audited_records.OUTPUT),
        "wheel": pin["wheel"],
        "select": normal,
        "stress": tested,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
