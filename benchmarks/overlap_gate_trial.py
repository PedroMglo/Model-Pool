"""Freeze a paired counterfactual refusal comparison before reading any new vector."""

import sys
import time

import balance_trial as historical
import centering_dev
import overlap_dev as dev
import overlap_vectors as build
import reciprocal_trial as prior
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read

from examples.overlap_gate import propose
from model_pool_mcp.qualification import seal

PLAN = HERE / "overlap-gate-plan.json"
PRED = build.ROOT / "predictions.json"
SEAL = build.ROOT / "predictions.seal"
REPORT = HERE / "results/overlap-gate.json"
PRIMARY = "stress-team"
CONTROLS = ["defer", "lexical", "raw-e5", "raw-mini", "consensus", "cascade", "margin"]


def pin():
    require(build.pin() == read(build.PLAN), "Index configuration")
    _, rows = build.build.inventory()
    history = read(dev.OUT)
    require(
        not set(rows) & set(history["origins"])
        and len(history["origins"]) == 15
        and all(digest(HERE / k) == v for k, v in history["helpers"].items()),
        "Calibration history",
    )
    calibrated = {
        name: {"models": entry["models"], "params": entry["best"]["params"]}
        for name, entry in history["choices"].items()
    }
    team = calibrated[PRIMARY]["params"]
    for single in ("mini", "e5"):
        calibrated["matched-" + single] = {
            "models": dev.MODELS[single],
            "params": team | {"first_weight": 1},
        }
    for name, override in (
        ("equal", {"first_weight": 0.5}),
        ("no-penalty", {"penalty": 0}),
        ("no-support", {"support": 0}),
    ):
        calibrated[name] = {"models": dev.MODELS["team"], "params": team | override}
    fixed = read(build.prior.PLAN)["settings"]
    calibrated["support-only"] = {
        "models": fixed["models"],
        "params": {
            "first_weight": fixed["params"]["first_weight"],
            "threshold": fixed["params"]["threshold"],
            "penalty": 0,
            "support": 0.5,
        },
    }
    old = read(historical.PLAN)["arms"]
    reference = {
        k: old[k]
        for k in ("balanced-e5", "balanced-mini", "balanced-team", "fixed-local")
    }
    require(reference["fixed-local"] == fixed, "Earlier rule")
    return {
        "build": digest(build.PLAN),
        "calibration": digest(dev.OUT),
        "views": dev.VIEWS,
        "partition": seal(list(dev.panels(rows))),
        "primary": PRIMARY,
        "arms": calibrated,
        "reference": reference,
        "controls": CONTROLS,
        "adapters": {
            k: digest(HERE / k)
            for k in (
                "overlap_gate_trial.py",
                "overlap_gate_score.py",
                "balance_trial.py",
                "anchor_score.py",
                "center_audit.py",
                "reciprocal_score.py",
            )
        },
        "decision": "Apply identical configuration in both locales. A link costs ten if wrong and an available omission costs one. Require strictly lower pooled loss than every control separately in each locale, >=98% precision when nonempty in every panel, >=50% source coverage when at least 64 partners exist, zero disjoint links. No promotion. Separately test whole-list abstention for <=32 partners versus >=48, target at least 95% recall in each class and locale. Stress near-duplicates separately.",
        "design": "80 sources per app and view. Same 80 in seven dependent panels. Hashed missing partners get replacements from the same app. For near, greedily replace 16 English originals with the spare entries closest by English character trigram Jaccard. Only the scorer knows keys and membership. All alternatives share the same index and ceiling of two sets of 10 passage batches per panel. 60s/3500MiB/one CPU thread per encoder call and ten seconds per consumer arm. Report actual shared build costs and consumer times separately.",
    }


def apply(space, arm):
    result = propose([space[m] for m in arm["models"]], **arm["params"])
    return {
        "links": [[p["source"], p["target"]] for p in result["links"]],
        "status": result["status"],
        "eligible": result["eligible"],
        "required": result["required"],
    }


def predict():
    spec = pin()
    require(
        spec == read(PLAN) and not PRED.exists() and not SEAL.exists(), "Freeze first"
    )
    _, rows = build.build.inventory()
    values, cost = prior.index(rows)
    require(0 < cost["elapsed"] <= 1200, "Index deadline")
    outputs = {}
    for app, block, view, x, y in dev.panels(rows):
        space = centering_dev.space(values, app, x, y)
        left = [rows[app][k][0] for k in x]
        right = [rows[app][k][1] for k in y]
        start = time.monotonic()
        matrices = {m: [prior._cosines(v, b) for v in a] for m, (a, b) in space.items()}
        controls = prior.proposals(matrices, left, right, {})
        elapsed = time.monotonic() - start
        require(
            set(controls) == set(CONTROLS) and 0 < elapsed <= 10, "Control execution"
        )
        methods = {}
        for name, arm in (spec["arms"] | spec["reference"]).items():
            start = time.monotonic()
            out = (
                apply(space, arm)
                if name in spec["arms"]
                else {"links": historical.apply(space, arm)}
            )
            elapsed_arm = time.monotonic() - start
            require(0 < elapsed_arm <= 10, "Consumer budget")
            methods[name] = out | {"seconds": elapsed_arm}
        outputs[f"{app}/{block}/{view}"] = {
            "controls": {k: sorted(v) for k, v in controls.items()},
            "control_seconds": elapsed,
            "methods": methods,
        }
    save(PRED, {"panels": outputs, "cost": cost})
    save(
        SEAL,
        {
            "plan": digest(PLAN),
            "output": digest(PRED),
            "index": digest(build.build.WORK / "seal"),
        },
    )


if __name__ == "__main__":
    with build.study():
        if sys.argv[1:] == ["pin"]:
            save(PLAN, pin())
        elif sys.argv[1:] == ["predict"]:
            predict()
        else:
            raise SystemExit(2)
