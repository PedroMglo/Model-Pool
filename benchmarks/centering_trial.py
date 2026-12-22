"""Set aside intermediate density stress tests and judge only sealed predictions."""

import json
import sys
import time
from collections import Counter, defaultdict
from unittest.mock import patch

import centering_dev as dev
import centering_split as split
import centering_vectors as build
import reciprocal_score as score
import reciprocal_trial as prior
from check import HERE, LOCK, digest, require
from horizon_trial import save
from squad_context import read

from examples import centered_pairs
from model_pool_mcp.qualification import seal

ROOT = build.ROOT
PLAN = HERE / "centering-plan.json"
PRED = ROOT / "predictions.json"
SEAL = ROOT / "predictions.seal"
TEAM = "team-split"
PRIMARY_VIEWS = tuple(prior.VIEWS)
VIEWS = {**prior.VIEWS, "two_fifths": 32, "three_fifths": 48}


def plan():
    require(build.index_plan() == read(build.INDEX), "Index changed")
    source = read(dev.DEV)
    route = read(split.SPLIT)
    require(
        source["numpy"] == dev.np.__version__
        and route["development"] == digest(dev.DEV)
        and all(digest(HERE.parent / k) == v for k, v in source["pins"].items())
        and all(digest(HERE / k) == v for k, v in route["programs"].items()),
        "Development changed",
    )
    _, rows = prior.build.inventory()
    controls = read(prior.PLAN)
    singles = [
        *score.SINGLES,
        "e5-split",
        "mini-split",
        *(k for k in source["winners"] if k.startswith(("e5-", "mini-"))),
    ]
    return {
        "protocol": LOCK,
        "inputs": digest(build.INDEX),
        "index": digest(prior.build.WORK / "seal"),
        "programs": {
            k: digest(HERE / k)
            for k in (
                "centering_trial.py",
                "reciprocal_score.py",
                "results/centering-dev.json",
                "results/centering-split.json",
                "reciprocal-plan.json",
            )
        },
        "views": VIEWS,
        "partition": seal(list(prior.groups(rows))),
        "primary": TEAM,
        "singles": singles,
        "arms": [
            *controls["arms"],
            *controls["controls"],
            *source["winners"],
            *(k + "-split" for k in split.ROUTES),
        ],
        "fixed": {k: r["best"]["params"] for k, r in source["winners"].items()},
        "rules": {
            regime: {label: r["params"] for label, r in group.items()}
            for regime, group in route["rules"].items()
        },
        "design": "Same methods and per-view ceiling as reciprocal-plan, using the new MCP indexes. Rank in memory, no new model calls. Compare 16 singles and the previous teams, Jaccard and defer. Diagnose two unseen intermediate densities, 32 and 48 true translations per 80. Never pass view or references to policy. Freeze all proposals and routes before scoring.",
        "decision": "Require per application precision >=98% on each of complete, partial and sparse with >=50% source coverage on complete and partial and at least one proposal on sparse. Zero links when disjoint. Strictly lower loss than each single, lexical and defer across the four primary views per application, counting ten per wrong link, one per omitted available. Report comparison against other teams and both intermediate stresses separately. No automatic promotion.",
    }


def choose(spaces, params, label, raw):
    allowed = {"team": {dev.A, dev.B}, "mini": {dev.B}, "e5": {dev.A}}[label]
    require(set(spaces) == allowed, "Unexpected encoder")
    route = split.route(raw)
    rule = params[route][label]
    require(set(rule["weights"]) == allowed, "Missing encoder")
    return route, centered_pairs.match(spaces, **rule)


def predict(pin, rows):
    values, cost = prior.index(rows)
    cases = {}
    for app, i, view, left, right in prior.groups(rows):
        spaces = dev.space(values, app, left, right)
        matrices = {
            m: centered_pairs.cosine(*v, centered=False).tolist()
            for m, v in spaces.items()
        }
        outputs = prior.proposals(
            matrices,
            [rows[app][k][0] for k in left],
            [rows[app][k][1] for k in right],
            split.BASELINE,
        )
        for k, r in pin["fixed"].items():
            outputs[k] = centered_pairs.match({m: spaces[m] for m in r["weights"]}, **r)
        routes = {}
        for label, control in split.ROUTES.items():
            subset = (
                spaces
                if label == "team"
                else {m: spaces[m] for m in (dev.A if label == "e5" else dev.B,)}
            )
            routes[label], outputs[label + "-split"] = choose(
                subset, pin["rules"], label, outputs[control]
            )
        require(sorted(outputs) == sorted(pin["arms"]), "Missing variant")
        cases[f"{app}/{i}/{view}"] = {
            "links": {k: sorted(map(list, v)) for k, v in outputs.items()},
            "routes": routes,
        }
    return {"index": cost, "cases": cases}


def assess(methods, singles):
    return {
        "methods": {k: score.measure(v) for k, v in methods.items()},
        "team_vs": {
            k: score.contrast(methods[TEAM], v) for k, v in methods.items() if k != TEAM
        },
        "unique": sum(
            x == "ok" and all(methods[m][i] != "ok" for m in singles)
            for i, x in enumerate(methods[TEAM])
        ),
    }


def judge(views, singles):
    failed = []
    total = Counter()
    for view in PRIMARY_VIEWS:
        m = views[view]["methods"]
        total.update({k: v["loss"] for k, v in m.items()})
        r = m[TEAM]
        if view == "disjoint":
            if r["accepted"]:
                failed.append("disjoint")
        else:
            if not r["accepted"] or 50 * r["wrong"] > r["accepted"]:
                failed.append(view + "_precision")
            if view != "sparse" and 2 * r["accepted"] < r["sources"]:
                failed.append(view + "_coverage")
    for k in [*singles, "defer", "lexical"]:
        if total[k] <= total[TEAM]:
            failed.append("loss_vs_" + k)
    return {"loss": total, "failed": failed}


def report(pin, rows):
    receipt = read(SEAL)
    require(
        receipt["plan"] == digest(PLAN) and receipt["predictions"] == digest(PRED),
        "Receipt",
    )
    results = read(PRED)
    data = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    routes = defaultdict(Counter)
    for app, i, view, left, right in prior.groups(rows):
        item = results["cases"].pop(f"{app}/{i}/{view}")
        require(
            len(set(left) & set(right)) == VIEWS[view]
            and sorted(item["links"]) == sorted(pin["arms"]),
            "Population",
        )
        for label, control in split.ROUTES.items():
            observed = item["routes"][label]
            require(observed == split.route(item["links"][control]), "Routing")
            routes[app][view + "/" + label + "/" + observed] += 1
        for arm, links in item["links"].items():
            outcomes = score.actions(left, right, links)
            for name in (app, "pooled"):
                data[name][view][arm].extend(outcomes)
    require(not results["cases"], "Unexpected blocks")
    outputs = {
        k: {view: assess(m, pin["singles"]) for view, m in v.items()}
        for k, v in data.items()
    }
    return {
        "protocol": LOCK,
        "receipt": receipt,
        "index": results["index"],
        "routes": routes,
        "results": outputs,
        "primary": {k: judge(outputs[k], pin["singles"]) for k in build.APPS},
        "scope": "Consumer logic on MCP passage vectors. Descriptive paired views. Neither an independent translation check nor qualification of the native align endpoint.",
    }


def main(mode):
    pin = plan()
    if mode == "plan":
        save(PLAN, pin)
        return
    require(pin == read(PLAN), "Plan drift")
    _, rows = prior.build.inventory()
    if mode == "score":
        print(json.dumps(report(pin, rows), allow_nan=False, indent=2))
        return
    start = time.monotonic()
    predictions = predict(pin, rows)
    elapsed = time.monotonic() - start
    require(plan() == pin, "Changed plan")
    if mode == "run":
        save(PRED, predictions)
        save(
            SEAL,
            {"plan": digest(PLAN), "predictions": digest(PRED), "seconds": elapsed},
        )
    else:
        require(
            mode == "check"
            and read(PRED) == predictions
            and read(SEAL)["predictions"] == digest(PRED),
            "Predictions",
        )


if __name__ == "__main__":
    with build.study(), patch.object(prior, "VIEWS", VIEWS):
        main(sys.argv[1])
