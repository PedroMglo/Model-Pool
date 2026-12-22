"""Evaluate the effect of linked stress evidence on offline selection."""

import json
import math
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import fitcost
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network

from model_pool_mcp.qualification import read_record, seal

PLAN = HERE / "stress-choice-plan.json"
ROOT = HERE.parent / "artifacts/benchmarks/v1/stresschoice"
INDEX = HERE / "results/fitcost.json"
STUDIES = ("assignment", "link-cost", "adaptive", "distractors", "overlap", "certainty")
PROFILES = fitcost.PROFILES
FIXED = (
    "e5-small",
    "paraphrase-minilm",
    "consensus",
    "cascade",
    "assignment",
    "dual_cosine",
)


def path(key):
    return fitcost.BASE / (key + ".json")


def paired():
    """Only frozen measurements used in the original comparison and their diagnostics."""
    mapping = {}
    for group in fitcost.groups():
        if group["study"] not in STUDIES:
            continue
        key = (group["study"], group["origin"])
        mapping[key] = {
            name: [item["record"]] for name, item in group["methods"].items()
        }
    require(len(mapping) == 18, "Held groups")
    if PLAN.exists():
        records = fitcost.read(PLAN)["records"]
        for (study, origin), methods in mapping.items():
            pins = records[study][origin]
            require(
                {k: v[0] for k, v in pins.items()}
                == {k: v[0] for k, v in methods.items()},
                "Changed primary",
            )
            mapping[study, origin] = pins
    else:
        import ledger

        index = {}
        for r in ledger.build():
            if r.scope.channel == "analyze" and r.scope.split == "diagnostic":
                index.setdefault(
                    (r.preregistration, r.scope.origin, r.configuration), []
                ).append(r.key)
        for (_, origin), methods in mapping.items():
            for name, pair in methods.items():
                primary = read_record(path(pair[0]))
                (linked,) = index[primary.preregistration, origin, name]
                pair.append(linked)
    return {
        s: {o: methods for (study, o), methods in mapping.items() if study == s}
        for s in STUDIES
    }


def pin(wheel):
    verify()
    records = paired()
    keys = [
        key
        for apps in records.values()
        for methods in apps.values()
        for pair in methods.values()
        for key in pair
    ]
    require(len(keys) == len(set(keys)) == 258, "Coverage")
    for key in keys:
        require(read_record(path(key)).key == key, "Record")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "wheel": digest(wheel),
        "installed": check_install(wheel, digest(wheel)),
        "network": network(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "fitcost.py",
                "results/fitcost.json",
                "results/team-value.json",
                "check.py",
                "disconnected_trial.py",
                "context_migration.py",
            )
        },
        "profiles": PROFILES,
        "scores": fitcost.SCORES,
        "records": records,
        "fixed": list(FIXED),
        "design": "Retrospective leave-one-application-out replay, six existing campaigns with paired diagnostics and three applications each. Same score and resource limits as fitcost. Exclude cascade without diagnostics and Belebele without peers. Known outcomes, no retuning or new inference.",
        "criterion": "Compare the old selector with mandatory stress checks and each common fixed control. Pass requires satisfying both views on the held application. Separate wrong choices, missed feasible choices and deferrals when all fail. Diagnostics never count as independent repeats. No promotion.",
    }


def invoke(mode, keys, limits):
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "model_pool_mcp.cli",
            "qualification",
            mode,
            json.dumps(limits),
            *(path(k) for k in keys),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    require(not proc.stderr and os.fsencode(ROOT) not in proc.stdout, "Private output")
    return json.loads(proc.stdout)["selection"]


def predict(wheel):
    plan = pin(wheel)
    require(plan == fitcost.read(PLAN), "Plan")
    outputs = []
    for study, apps in plan["records"].items():
        for origin, held in apps.items():
            peers = {k: v for k, v in apps.items() if k != origin}
            training = [pair for group in peers.values() for pair in group.values()]
            require(len(peers) == 2 and len(training) == 2 * len(held), "Peer count")
            for label, profile in PROFILES.items():
                metric = "link_f1" if study == "assignment" else "loss_per_source_10"
                limits = {**profile, "score_limit": fitcost.SCORES[metric]}
                old = invoke("--select", [a for a, _ in training], limits)
                new = invoke("--stress", [k for pair in training for k in pair], limits)
                require(
                    old["choice"] == new["evaluation_choice"]
                    and new["origins"] == sorted(peers)
                    and new["promotion"] is False,
                    "Pairing",
                )
                outputs.append([study, origin, label, new])
            print(study, origin, file=sys.stderr, flush=True)
    require(plan == pin(wheel), "Drift")
    fitcost.save(ROOT / "predictions.json", outputs)
    fitcost.save(
        ROOT / "seal",
        {"plan": digest(PLAN), "predictions": digest(ROOT / "predictions.json")},
    )


def failures(pair, limits):
    a, b = (read_record(path(key)) for key in pair)
    require(
        a.scope.split == "evaluation"
        and b.scope.split == "diagnostic"
        and a.preregistration == b.preregistration
        and a.configuration_sha256 == b.configuration_sha256
        and a.scope.dataset == b.scope.dataset,
        "Mismatched pair",
    )
    return fitcost.failures(a, limits) + [
        "stress." + x
        for x in fitcost.failures(b, limits)
        if x != "no_independent_evaluation"
    ]


def status(choice, issues):
    if choice is None:
        return "missed" if any(not v for v in issues.values()) else "defer"
    return "fail" if issues[choice] else "pass"


def summary(cases):
    require(len(cases) == 18 and len({x["origin"] for x in cases}) == 18, "Population")
    labels = ("select", "stress", *FIXED)
    counts = {k: Counter() for k in labels}
    for case in cases:
        for name in labels:
            choice = case[name] if name in ("select", "stress") else name
            counts[name][status(choice, case["issues"])] += 1
    return counts


def score(wheel):
    plan = pin(wheel)
    require(
        plan == fitcost.read(PLAN)
        and fitcost.read(ROOT / "seal")
        == {"plan": digest(PLAN), "predictions": digest(ROOT / "predictions.json")},
        "Prediction seal",
    )
    old = fitcost.read(INDEX)["results"]
    results = {k: [] for k in PROFILES}
    for study, origin, label, out in fitcost.read(ROOT / "predictions.json"):
        apps = plan["records"][study]
        require(
            out["limits"]
            == {**PROFILES[label], "score_limit": fitcost.SCORES[out["metric"]]},
            "Limits",
        )
        (prior,) = [x for x in old[label]["cases"] if x["origin"] == origin]
        require(
            out["evaluation_choice"] == prior["choice"]
            and out["origins"] == sorted(set(apps) - {origin}),
            "Historical choice",
        )
        acceptable = []
        require(set(out["options"]) == set(apps[origin]), "Controls")
        for name, option in out["options"].items():
            peers = {k: apps[k][name] for k in out["origins"]}
            require(
                option["records"] == {k: v[0] for k, v in peers.items()}
                and option["stress_records"] == {k: v[1] for k, v in peers.items()},
                "Evidence",
            )
            expected = {
                k: bad for k, v in peers.items() if (bad := failures(v, out["limits"]))
            }
            for i, key in enumerate(("total_ms", "stress_total_ms")):
                require(
                    option[key]
                    == math.fsum(
                        read_record(path(v[i])).resources.total_ms
                        for v in peers.values()
                    ),
                    "Timing",
                )
            require(option["rejected"] == expected, "Eligibility")
            if not expected:
                acceptable.append((option["total_ms"], name))
        require(
            out["choice"] == (min(acceptable)[1] if acceptable else None), "Decision"
        )
        issues = {name: failures(v, out["limits"]) for name, v in apps[origin].items()}
        results[label].append(
            {
                "study": study,
                "origin": origin,
                "select": prior["choice"],
                "stress": out["choice"],
                "issues": issues,
                "receipt": seal(out),
            }
        )
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "seal"),
        "summary": {k: summary(v) for k, v in results.items()},
        "cases": results,
        "promotion": False,
    }


if __name__ == "__main__":
    action, w = sys.argv[1:]
    wheel = Path(w)
    if action == "plan":
        fitcost.save(PLAN, pin(wheel))
    elif action == "predict":
        predict(wheel)
    elif action == "score":
        print(json.dumps(score(wheel), sort_keys=True, allow_nan=False, indent=2))
    else:
        raise ValueError("Action")
