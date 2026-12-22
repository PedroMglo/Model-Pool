"""Audit direct MCP trials and report paired errors per view and application."""

import json
from collections import Counter, defaultdict

import dense_trial as trial
import reciprocal_score as score
from check import HERE, LOCK, digest, require
from squad_context import read

from model_pool_mcp.qualification import seal


def assess(actions, costs):
    candidate = actions[trial.TEAM]
    return {
        "methods": {k: score.measure(v) for k, v in actions.items()},
        "vs": {
            k: score.contrast(candidate, v)
            for k, v in actions.items()
            if k != trial.TEAM
        },
        "costs": costs,
    }


def reasons(result):
    c = result["methods"][trial.TEAM]
    failures = []
    if not c["accepted"] or 50 * c["wrong"] > c["accepted"]:
        failures.append("precision")
    if 2 * c["accepted"] < c["sources"]:
        failures.append("coverage")
    if c["loss"] >= result["methods"]["e5-small-reciprocal"]["loss"]:
        failures.append("loss")
    return failures


def report():
    pin = trial.plan()
    receipt = read(trial.WORK / "seal")
    machine = read(trial.ROOT / "machine.json")
    require(
        pin == read(trial.PLAN)
        and receipt["plan"] == machine["plan"] == digest(trial.PLAN),
        "Study changed",
    )
    _, _, cases = trial.inventory()
    require(seal(cases) == pin["partition"], "Inventory")
    values = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    costs = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    versions = set()
    counts = Counter()
    for i, (case, sha) in enumerate(zip(cases, receipt["files"], strict=True)):
        path = trial.WORK / f"{i}.json"
        require(digest(path) == sha, "Prediction changed")
        row = read(path)
        versions.add(row["protocol"])
        name, block, view, left, right = case
        require(
            row["case"] == seal(case)
            and set(row["outputs"]) == set(trial.ARMS) | {"lexical"}
            and len(left) == len(right) == 80
            and len(set(left) & set(right)) == trial.VIEWS[view],
            "View",
        )
        for arm, item in row["outputs"].items():
            decisions = score.actions(left, right, item["links"])
            for key in (name, "pooled"):
                values[key][view][arm].extend(decisions)
            if arm == "lexical":
                continue
            parity = (
                3
                if not block and arm == trial.TEAM and view in ("complete", "disjoint")
                else 0
            )
            require(
                item["parity"] == parity
                and item["denials"] == 3
                and item["loads"] == 2
                and item["steps"] == 11
                and 0 < item["seconds"] <= pin["policy"]["max_seconds"]
                and 0 < item["peak"] <= pin["policy"]["max_mib"] * 1024
                and (not item["links"]) == ("abstention" in item),
                "Cost",
            )
            costs[name][view][arm].append(
                {k: v for k, v in item.items() if k != "links"}
            )
            counts.update(
                analyze=1,
                preview=1,
                denials=3,
                parity=parity,
                abstentions=int(not item["links"]),
            )
    require(
        len(versions) == 1 and counts["analyze"] == 120 and counts["parity"] == 18,
        "Campaign",
    )
    outputs = {
        k: {view: assess(a, costs[k][view]) for view, a in v.items()}
        for k, v in values.items()
    }
    gates = {}
    for app in trial.APPS:
        views = outputs[app]
        gates[app] = {k: reasons(views[k]) for k in ("complete", "partial")}
        if views["disjoint"]["methods"][trial.TEAM]["accepted"]:
            gates[app]["complete"].append("disjoint")
    return {
        "protocol": LOCK,
        "receipt": receipt,
        "machine": machine,
        "scorer": digest(HERE / "dense_score.py"),
        "version": versions.pop(),
        "counts": counts,
        "results": outputs,
        "gates": gates,
        "scope": "Experimental single-encoder suggestions on new application catalogs. Repeated views are dependent. Costs per block of 80, excluding preview, denials, parity and scoring. One hardware sample during execution, no full privacy or network-attempt instrumentation. No critical verification or promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
