"""Sign correction fixed before unsealing. Keep the original scorer unchanged."""

import json
from collections import Counter, defaultdict

import paired
import peer_passages_score as peer
from check import digest, require
from cqa_score import audit, clusters, judgments
from cqa_trial import FILES, PLAN, ROOT, WORK, N, plan, read, tasks
from passage_trial import A, B


def measure(rows, labels):
    units = clusters(labels)
    samples = []
    groups = defaultdict(list)
    differences = Counter()
    for q, ids, guesses, exact in rows:
        relevant = labels[q]
        outcomes = {
            k: (
                "withheld"
                if v is None
                else "correct"
                if ids[v] in relevant
                else "wrong"
            )
            for k, v in guesses.items()
        }
        sample = (units[q], outcomes)
        samples.append(sample)
        groups["present" if relevant.intersection(ids) else "absent"].append(sample)
        groups["literal" if exact else "semantic"].append(sample)
        groups["offered" if guesses["local"] is not None else "refused"].append(sample)
        for k in ("adaptive", "full", "local"):
            correct = outcomes[k] == "correct"
            both = [outcomes[which] == "correct" for which in (A, B)]
            differences[k + ".only_team"] += int(correct and not any(both))
            differences[k + ".lost_both"] += int(not correct and all(both))
    savings = {
        k: paired.paired(
            [
                (unit, -peer.loss(r[k], 10), -peer.loss(r["local"], 10))
                for unit, r in samples
            ]
        )
        for k in ("adaptive", "index", A, B, "withhold")
    }
    methods = peer.summarize(samples)
    for k, v in savings.items():
        require(
            v["delta"]
            == (methods[k]["cost"]["10"] - methods["local"]["cost"]["10"])
            / len(samples),
            "Loss direction",
        )
    return {
        "methods": methods,
        "savings": savings,
        "exclusive": dict(differences),
        "queries": len(samples),
        "units": len(set(units.values())),
        "positives": sum(map(len, labels.values())),
        "groups": {
            k: {"n": len(v), "methods": peer.summarize(v)} for k, v in groups.items()
        },
    }


def score():
    stamp = read(WORK / "seal")
    pin = read(PLAN)
    require(
        (ROOT / "stamp").read_text().strip() == digest(WORK / "seal")
        and stamp["plan"] == digest(PLAN)
        and {p.name for p in WORK.glob("*.json")}
        == set(stamp["files"])
        == {f"{i:04}.json" for i in range(N)}
        and all(digest(WORK / name) == sha for name, sha in stamp["files"].items()),
        "Seal",
    )
    items, documents = tasks()
    require(pin == plan(items), "Drift")
    rows, reasons, costs, longest = audit(items, stamp, pin)
    key = "qrels/english/test.tsv"
    require(digest(ROOT / key) == FILES[key], "Reference")
    labels = judgments(ROOT / key, {item[0] for item in items}, documents)
    result = measure(rows, labels)
    return {
        "plan": digest(PLAN),
        "receipts": digest(WORK / "seal"),
        "costs": costs,
        "wall": stamp["wall"],
        "preparation": stamp["preparation"],
        "case_max": longest,
        "checks": {
            "precision": (result["methods"]["local"]["precision"] or 0) >= 0.98,
            "loss": result["savings"]["adaptive"]["interval"][0] > 0,
            "loads": costs["analyze"]["loads"] <= costs["adaptive"]["loads"],
        },
        "decisions": reasons,
        "parity": len(rows),
        "promotion": False,
        **result,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
