"""Descriptive sensitivity to missing partners on already measured populations."""

import json
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

FILES = ("overlap", "certainty", "belebele")
RATES = (0, 1, 5, 10, 20, 50, 100)


def counts(row):
    """Treat a wrong decision and a withheld true translation as different outcomes."""
    normalized = {
        "n": row.get("eligible", row.get("sources")),
        "available": row.get("targets", row.get("available")),
        "errors": row.get("false_links", row.get("wrong")),
        "missing_links": row.get("false_on_missing", row.get("on_missing")),
        "failed": row.get("failed_rows", row.get("failed")),
        **{k: row[k] for k in ("accepted", "correct", "loss")},
    }
    n, t = normalized["n"], normalized["available"]
    errors, absent = normalized["errors"], normalized["missing_links"]
    withheld = t - row["accepted"] + absent
    require(
        n > 0
        and 0 <= t <= n
        and 0 <= absent <= min(n - t, errors)
        and 0 <= row["correct"] == row["accepted"] - errors <= t
        and withheld >= 0
        and 0 <= row["accepted"] <= n
        and normalized["failed"] >= 0
        and (normalized["failed"] or row["loss"] == 10 * errors + withheld),
        "Inconsistent action counts",
    )
    return normalized


def boundary(nominal, penalty, inclusive):
    """Solve (1-q)*nominal >= q*penalty or its strict version on 0<=q<1."""
    require(penalty >= 0, "Negative penalty")
    if nominal < 0 or (not nominal and not inclusive):
        return None
    if not penalty:
        return {"numerator": 1, "denominator": 1, "inclusive": False}
    return {
        "numerator": nominal,
        "denominator": nominal + penalty,
        "inclusive": inclusive,
    }


def evaluate(partial, disjoint):
    p, d = counts(partial), counts(disjoint)
    require(p["available"] and not d["available"], "Wrong pairing")
    if p["failed"] or d["failed"]:
        return {"error": "incomplete"}
    a, b = p["n"], d["n"]
    pp = (
        boundary(
            (100 * p["correct"] - 98 * p["accepted"]) * b, 98 * d["accepted"] * a, True
        )
        if p["accepted"]
        else None
    )
    benefit = boundary((p["available"] - p["loss"]) * b, d["loss"] * a, False)
    scenarios = {}
    for q in RATES:

        def mix(key, first=(100 - q) * b, second=q * a):
            return first * p[key] + second * d[key]

        accepted = mix("accepted")
        correct = mix("correct")
        savings = mix("available") - mix("loss")
        scenarios[str(q)] = {
            "precision": correct / accepted if accepted else None,
            "coverage": accepted / (100 * a * b),
            "saving_per_source": savings / (100 * a * b),
            "both": bool(accepted and 100 * correct >= 98 * accepted and savings > 0),
        }
    return {
        "partial": p,
        "disjoint": d,
        "precision_boundary": pp,
        "saving_boundary": benefit,
        "false_links_on_disjoint": d["accepted"],
        "scenarios": scenarios,
    }


def audit(name, report):
    if name == "belebele":
        rows = report["results"]
        groups = {name: (rows["partial"], rows["disjoint"])}
    else:
        require(report["partial"].keys() == report["disjoint"].keys(), "Missing groups")
        groups = {k: (p, report["disjoint"][k]) for k, p in report["partial"].items()}
    output = {}
    for k, (pa, di) in groups.items():
        a, b = pa["methods"], di["methods"]
        require(a.keys() == b.keys(), "Missing comparator")
        require(
            all(
                len({(counts(r)["n"], counts(r)["available"]) for r in m.values()}) == 1
                for m in (a, b)
            ),
            "Different populations",
        )
        output[k] = {arm: evaluate(r, b[arm]) for arm, r in a.items()}
    return output


def report():
    verify()
    files = {k: HERE / "results" / (k + ".json") for k in FILES}
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "inputs": {k: digest(f) for k, f in files.items()},
        "groups": {k: audit(k, json.loads(f.read_text())) for k, f in files.items()},
        "scope": "Post hoc. q is the share of individual sources drawn from entire disjoint lists. Mix rates per source using each population's own denominator. No new inferences, rerouting, policy price change or independent replication. Price ten per false match and one per withheld available link. A false match to an available source is charged once. Strict savings compared to returning no links. Boundaries are for q below one, null if never satisfied. Evaluate the all-disjoint endpoint separately. No assumptions about the frequency of missing translations in deployment.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
