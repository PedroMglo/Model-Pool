"""Leave one application out when choosing a sufficient alignment method offline."""

import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from qualification_probe import BASE

from model_pool_mcp.qualification import read_record, seal

PLAN = HERE / "fitcost-plan.json"
SOURCE = HERE / "results/team-value.json"
SINGLES = ("e5-small", "paraphrase-minilm")
PROFILES = {
    "base": {"minimum_coverage": 0.5},
    "coverage": {"minimum_coverage": 0.8},
    "latency": {"minimum_coverage": 0.5, "max_p95_ms": 10000},
    "memory": {"minimum_coverage": 0.5, "max_peak_mib": 1024},
}
SCORES = {"loss_per_source_10": 0.5, "link_f1": 0.8}
ROOT = BASE.parent / "v1/fitcost"


def read(path):
    return json.loads(path.read_text())


def groups():
    return read(SOURCE)["groups"]


def path(method):
    return BASE / (method["record"] + ".json")


def split(rows):
    for held in rows:
        peers = [
            r
            for r in rows
            if r["study"] == held["study"] and r["origin"] != held["origin"]
        ]
        if len(peers) < 2:
            require(held["study"] == "belebele", "Missing applications")
            continue
        require(len(peers) == 2 and len({p["origin"] for p in peers}) == 2, "Origins")
        yield held, peers


def pin(wheel):
    verify()
    source = read(SOURCE)
    require(
        source["protocol"] == LOCK
        and source["ledger"] == digest(HERE / "results/ledger.json"),
        "Ledger",
    )
    records = []
    for group in groups():
        for name, method in group["methods"].items():
            record = read_record(path(method))
            require(
                record.configuration == name
                and record.scope.origin == group["origin"]
                and record.metric == group["metric"],
                "Source record",
            )
            records.append(record.key)
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "source": digest(SOURCE),
        "records": seal(sorted(records)),
        "profiles": PROFILES,
        "scores": SCORES,
        "network": network(),
        "wheel": digest(wheel),
        "files": check_install(wheel, digest(wheel)),
        "design": "Retrospective replay of earlier campaigns. Seven studies with three applications each. Belebele has no peers. Each CLI receives only two origins in the same study, including single encoders and teams. Pick the cheapest sufficient method across both origins, otherwise abstain. Four operating points, no parameters fitted to held-out outcomes. Seal choices before rescoring.",
        "metrics": "Primary count satisfying every requirement on the held-out application. Report deferrals, failures, eligible alternatives, chosen cost vs cheapest sufficient, and the same floors for each fixed method where available. P95 refers to measured request latency in the original run. The records describe previous installations. No requalification, promotion or inference.",
    }


def invoke(paths, limits, home):
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "model_pool_mcp.cli",
            "qualification",
            "--select",
            json.dumps(limits),
            *paths,
        ],
        env={**os.environ, "MODEL_POOL_HOME": home},
        capture_output=True,
        timeout=60,
        check=True,
    )
    require(home.encode() not in result.stdout and not result.stderr, "Disclosure")
    return json.loads(result.stdout)["selection"]


def predict(wheel):
    require(pin(wheel) == read(PLAN), "Plan")
    outputs = []
    with tempfile.TemporaryDirectory() as home:
        for held, peers in split(groups()):
            paths = [path(v) for p in peers for v in p["methods"].values()]
            item = {"origin": held["origin"], "predictions": {}}
            for k, profile in PROFILES.items():
                limits = {**profile, "score_limit": SCORES[held["metric"]]}
                output = invoke(paths, limits, home)
                require(
                    set(output["origins"]) == {p["origin"] for p in peers}
                    and held["origin"] not in output["origins"]
                    and output["mode"] == "offline_only",
                    "Selection",
                )
                item["predictions"][k] = output
            outputs.append(item)
            print(len(outputs), file=sys.stderr, flush=True)
    require(pin(wheel) == read(PLAN), "Drift")
    save(ROOT / "choices.json", outputs)
    save(
        ROOT / "choices.seal",
        {"plan": digest(PLAN), "predictions": digest(ROOT / "choices.json")},
    )


def failures(row, limits):
    issues = list(row.blockers())
    if row.summary()["coverage"] < limits["minimum_coverage"]:
        issues.append("coverage_limit")
    if (
        row.direction == "max"
        and row.score < limits["score_limit"]
        or row.direction == "min"
        and row.score > limits["score_limit"]
    ):
        issues.append("score_limit")
    if "max_p95_ms" in limits and not 0 < row.resources.p95_ms <= limits["max_p95_ms"]:
        issues.append("latency_limit")
    if (
        "max_peak_mib" in limits
        and row.resources.max_rss_kib > limits["max_peak_mib"] * 1024
    ):
        issues.append("memory_limit")
    return issues


def evaluate(held, peers, prediction, profile):
    limits = {**profile, "score_limit": SCORES[held["metric"]]}
    records = {k: read_record(path(v)) for k, v in held["methods"].items()}
    training = {k: [read_record(path(p["methods"][k])) for p in peers] for k in records}
    expected = []
    for name, pair in training.items():
        candidate = prediction["options"][name]
        require(
            candidate["records"] == {r.scope.origin: r.key for r in pair}
            and records[name].configuration_sha256 == candidate["configuration_sha256"],
            "Configuration",
        )
        rejected = {
            r.scope.origin: problems for r in pair if (problems := failures(r, limits))
        }
        cost = sum(r.resources.total_ms for r in pair)
        require(
            rejected == candidate["rejected"] and candidate["total_ms"] == cost,
            "Cost or rejection",
        )
        if not rejected:
            expected.append((cost, name))
    choice = prediction["choice"]
    require(choice == (min(expected)[1] if expected else None), "Cost selection")
    errors = {k: failures(v, limits) for k, v in records.items()}
    adequate = {k: r.resources.total_ms for k, r in records.items() if not errors[k]}
    best = min(adequate, key=lambda k: (adequate[k], k)) if adequate else None
    status = (
        "pass"
        if choice in adequate
        else "fail"
        if choice
        else "missed"
        if best
        else "defer"
    )
    return {
        "origin": held["origin"],
        "study": held["study"],
        "from": prediction["origins"],
        "choice": choice,
        "status": status,
        "errors": errors,
        "cheapest": best,
        "ratio": adequate[choice] / adequate[best] if status == "pass" else None,
    }


def aggregate(cases):
    counts = Counter(r["status"] for r in cases)
    successes = [r for r in cases if r["status"] == "pass"]
    methods = sorted({name for r in cases for name in r["errors"]})
    return {
        "n": len(cases),
        "counts": dict(counts),
        "available": sum(r["cheapest"] is not None for r in cases),
        "cheapest": sum(r["ratio"] == 1 for r in successes),
        "single": sum(r["choice"] in SINGLES for r in cases),
        "single_pass": sum(r["choice"] in SINGLES for r in successes),
        "fixed": {
            name: {
                "n": sum(name in r["errors"] for r in cases),
                "pass": sum(r["errors"].get(name) == [] for r in cases),
            }
            for name in methods
        },
        "failures": dict(
            Counter(
                k
                for r in cases
                if r["status"] == "fail"
                for k in r["errors"][r["choice"]]
            )
        ),
    }


def score(wheel):
    require(
        pin(wheel) == read(PLAN)
        and read(ROOT / "choices.seal")
        == {"plan": digest(PLAN), "predictions": digest(ROOT / "choices.json")},
        "Receipt",
    )
    results = {}
    for name, profile in PROFILES.items():
        cases = []
        for (held, peers), item in zip(
            split(groups()), read(ROOT / "choices.json"), strict=True
        ):
            require(item["origin"] == held["origin"], "Ordering")
            cases.append(evaluate(held, peers, item["predictions"][name], profile))
        results[name] = {"summary": aggregate(cases), "cases": cases}
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "choices.seal"),
        "results": results,
    }


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    action, w = sys.argv[1:]
    if action == "plan":
        save(PLAN, pin(Path(w)))
    elif action == "predict":
        predict(Path(w))
    elif action == "score":
        print(json.dumps(score(Path(w)), indent=2, allow_nan=False))
    else:
        raise ValueError("Action")
