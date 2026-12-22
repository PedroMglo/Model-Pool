"""Commit methods and thresholds before consuming the new vector archive."""

import sys
import time

import anchor_dev as calibration
import anchor_trial as old
import balance_dev as dev
import balance_vectors as index
import reciprocal_trial as prior
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read

from examples import balanced_pairs as match
from model_pool_mcp.qualification import seal

PLAN = HERE / "balance-plan.json"
PRED = index.ROOT / "predictions.json"
SEAL = index.ROOT / "pairs.seal"
REPORT = HERE / "results/balance-pairs.json"
PRIMARY = "balanced-team"


def design():
    require(index.pin() == read(index.PLAN), "Index configuration")
    _, rows = index.build.inventory()
    history = read(dev.OUTPUT)
    require(
        not set(history["sources"]).intersection(rows)
        and len(history["sources"]) == 12
        and all(digest(HERE / k) == v for k, v in history["helpers"].items()),
        "Development origins",
    )
    arms = {}
    for name, row in history["choices"].items():
        arms[name] = {"models": row["models"], "params": row["choice"]["params"]}
        if len(row["models"]) == 2:
            arms[name + "-equal"] = {
                "models": row["models"],
                "params": row["by_weight"][0]["params"],
            }
    chosen = arms[PRIMARY]["params"]
    require(chosen["first_weight"] == 0.75 and chosen["balanced"], "Calibrated team")
    for label in ("mini", "e5"):
        arms["fixed-" + label] = {
            "models": calibration.GROUPS[label],
            "params": chosen | {"first_weight": 1},
        }
    arms["fixed-local"] = {
        "models": prior.MODELS,
        "params": chosen | {"balanced": False},
    }
    baseline = read(old.PLAN)
    require(
        digest(old.PLAN) == read(old.RESULT)["plan"]
        and set(baseline["arms"]).isdisjoint(arms),
        "Old methods",
    )
    return {
        "index": digest(index.PLAN),
        "vectors": digest(index.build.WORK / "seal"),
        "development": digest(dev.OUTPUT),
        "earlier": digest(old.PLAN),
        "partition": seal(list(prior.groups(rows))),
        "primary": PRIMARY,
        "arms": arms,
        "baselines": baseline["arms"],
        "controls": old.CONTROLS,
        "views": prior.VIEWS,
        "programs": {
            k: digest(HERE / k)
            for k in (
                "balance_trial.py",
                "balance_score.py",
                "balance_vectors.py",
                "balance_dev.py",
                "anchor_trial.py",
                "anchor_score.py",
                "reciprocal_trial.py",
                "reciprocal_score.py",
                "center_audit.py",
                "../examples/balanced_pairs.py",
                "../examples/anchor_pairs.py",
                "../examples/centered_pairs.py",
            )
        },
        "decision": "Calibrated balanced pair must beat every alternative in each complete and partial application, achieve at least 98% precision and 50% coverage with loss <=0.5/source. Charge 10 per wrong and 1 per skipped available, once per source. No disjoint proposals. Report sparse stress separately. No retuning, no promotion.",
        "design": "Two blocks per application. Four views of each block. Withhold hidden pair keys, labels and view from selectors. Compare calibrated singles, calibrated and equal blends, local substitution and participant removal at fixed parameters, all 20 controls from the previous trial. Each single has 1872 settings per method. The team considers three weights, with equal-weight control at 1872 settings.",
        "budget": "One shared MCP vector build up to 1200s. Maximum 20 batches of 16 per 80x80 panel per method. Each up to 60s, 3500 MiB, one worker thread and one step. At most ten seconds per matching method per panel. No model re-inference. Shared cost reported separately.",
    }


def apply(spaces, arm):
    rows = match.propose([spaces[k] for k in arm["models"]], **arm["params"])
    return [(p["source"], p["target"]) for p in rows]


def predict():
    pin = design()
    require(pin == read(PLAN) and not PRED.exists() and not SEAL.exists(), "Precommit")
    _, rows = index.build.inventory()
    values, meta = prior.index(rows)
    require(0 < meta["elapsed"] <= 1200, "Index budget")
    outputs = {}
    for app, block, view, x, y in prior.groups(rows):
        space = calibration.old.space(values, app, x, y)
        a, b = [rows[app][k][0] for k in x], [rows[app][k][1] for k in y]
        start = time.monotonic()
        matrices = {
            m: [prior._cosines(v, right) for v in left]
            for m, (left, right) in space.items()
        }
        controls = prior.proposals(matrices, a, b, {})
        elapsed = time.monotonic() - start
        require(
            set(controls) == set(old.CONTROLS) and 0 < elapsed <= 10, "Control budget"
        )
        chosen = {}
        for label, arm in (pin["arms"] | pin["baselines"]).items():
            start = time.monotonic()
            links = (
                apply(space, arm)
                if label in pin["arms"]
                else old.apply(space, arm, label)["links"]
            )
            duration = time.monotonic() - start
            require(0 < duration <= 10, "Selector budget")
            chosen[label] = {"links": links, "seconds": duration}
        outputs[f"{app}/{block}/{view}"] = {
            "controls": {k: sorted(v) for k, v in controls.items()},
            "control_seconds": elapsed,
            "arms": chosen,
        }
    require(pin == design() and len(outputs) == 24, "Case drift")
    save(PRED, {"outputs": outputs, "index": meta})
    save(SEAL, {"plan": digest(PLAN), "output": digest(PRED)})


if __name__ == "__main__":
    with index.study():
        if sys.argv[1:] == ["pin"]:
            save(PLAN, design())
        elif sys.argv[1:] == ["predict"]:
            predict()
        else:
            raise SystemExit(2)
