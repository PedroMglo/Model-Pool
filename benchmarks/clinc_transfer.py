"""Freeze a cost-sensitive review recommendation before opening CLINC judgments."""

import json
import sys
from pathlib import Path

from additional_records import RESULTS, clinc_support, missing_support
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read

from examples import review_choice
from model_pool_mcp import open_set

PLAN = HERE / "clinc-transfer-plan.json"
PRICE = (1, 10, 50)


def group(rows):
    by_name = {}
    for row in rows:
        key = row.configuration
        by_name.setdefault(key, {})[row.metric] = row
    return {
        k: (v["loss_per_source_10"], v["unsupported_false_rate"])
        for k, v in by_name.items()
    }


def plan():
    rows = group(missing_support())
    methods = read(HERE / "banking-plan.json")
    singles = {
        f"{m}.{rule}" for m in methods["ordered"] for rule in ("majority", "unanimous")
    }
    require(set(rows) == set(methods["deciders"]) and len(singles) == 6, "Source")
    selected = {}
    for price in PRICE:
        selected[str(price)] = {
            name: review_choice.choose(
                values, supported=4500, unsupported=count, error_cost=price
            )
            for name, count, values in (
                ("supported_only", 0, rows.values()),
                ("single", 1000, [rows[k] for k in sorted(singles)]),
                ("all", 1000, rows.values()),
            )
        }
    return {
        "source": digest(RESULTS / "banking-missing.json"),
        "target": digest(HERE / "clinc-plan.json"),
        "adapter": digest(Path(__file__)),
        "consumer": digest(Path(review_choice.__file__)),
        "engine": digest(Path(open_set.__file__)),
        "selection": selected,
        "scope": "Secondary analysis, outside the primary trial. Use BANKING77 with 15 missing classes as development. Fix rules for an expected 4500 supported and 1000 unsupported queries before CLINC labels are opened. Ignore unsupported traffic only for the naive baseline. Same processing budget. At cost 10 require 98% precision and lower loss than withholding, naive and single choices on both arms before replication. Costs 1 and 50 descriptive only. Reusing the same test population gives no additional replication. No promotion.",
    }


def report():
    pin = read(PLAN)
    require(pin == plan(), "Transfer identity")
    rows = group(clinc_support())
    arms = {}
    for arm in ("known", "plus"):
        scenarios = {}
        for price in PRICE:
            run = {}
            for name, choice in pin["selection"][str(price)].items():
                key = arm + "." + (choice["rule"] or "withhold")
                result = open_set.open_set(*rows[key], price)
                run[name] = {
                    "rule": choice["rule"],
                    **result["pooled"],
                    "false_outside": result["unsupported"]["false"],
                    "loss": result["loss"]["total"],
                }
            run["savings_vs_single"] = run["single"]["loss"] - run["all"]["loss"]
            run["savings_vs_supported_only"] = (
                run["supported_only"]["loss"] - run["all"]["loss"]
            )
            run["savings_vs_withhold"] = 4500 - run["all"]["loss"]
            scenarios[str(price)] = run
        arms[arm] = scenarios
    return {
        "plan": digest(PLAN),
        "source": digest(RESULTS / "clinc.json"),
        "arms": arms,
        "repeat": all(
            s["10"]["all"]["observed_precision_ge_98"]
            and all(
                s["10"][key] > 0
                for key in (
                    "savings_vs_single",
                    "savings_vs_supported_only",
                    "savings_vs_withhold",
                )
            )
            for s in arms.values()
        ),
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        require(
            not (
                HERE.parent / "artifacts/benchmarks/v1/clinc_oos/proposal-seal"
            ).exists()
            and not (RESULTS / "clinc.json").exists(),
            "Too late",
        )
        save(PLAN, plan())
    else:
        print(json.dumps(report(), sort_keys=True, allow_nan=False, indent=2))
