"""Audit independent score calculations, abstention and mistaken links."""

import json
import math
from pathlib import Path

import numpy as np
import overlap_gate_score as scorer
import overlap_gate_trial as trial
from check import digest, require
from squad_context import read

from examples.overlap_gate import propose


def reference(spaces, first_weight, threshold, penalty, support):
    # Scalar recomputation of allocations. Rows and columns have separate totals.
    matrices = []
    for left, right in spaces:
        sides = []
        for values in (left, right):
            unit = [v / math.hypot(*v) for v in values]
            means = [math.fsum(v) / len(values) for v in zip(*unit, strict=True)]
            sides.append([(v - means) / math.hypot(*(v - means)) for v in unit])
        matrices.append([[math.fsum(a * b) for b in sides[1]] for a in sides[0]])
    a, b = matrices[0], matrices[-1]
    n, m = len(a), len(a[0])

    def mass(i, j):
        return math.exp(
            (first_weight * a[i][j] + (1 - first_weight) * b[i][j] - 0.4) / 0.06
        )

    def allocate(removed):
        matrix = [
            [0 if (i, j) in removed else mass(i, j) for j in range(m)] for i in range(n)
        ]
        rows = list(map(math.fsum, matrix))
        cols = list(map(math.fsum, zip(*matrix, strict=True)))
        return {
            (i, j): matrix[i][j] / (1 + max(rows[i], cols[j]))
            for i in range(n)
            for j in range(m)
        }

    weights = allocate(set())
    primary = {e for e, w in weights.items() if w >= 0.500001}
    other = allocate(primary)
    kept = set()
    for i, j in primary:
        strongest = max(value for (u, v), value in other.items() if u == i or v == j)
        if weights[i, j] - penalty * strongest >= threshold:
            kept.add((i, j))
    return kept if len(kept) >= math.ceil(support * max(m, n)) else set()


def invariants():
    rng = np.random.default_rng(1322)
    trials = reviews = 0
    for _ in range(120):
        n, m = (int(x) for x in rng.integers(3, 14, size=2))

        def pair(d, n=n, m=m):
            a, b = rng.normal(size=(n, d)), rng.normal(size=(m, d))
            k = int(rng.integers(0, min(n, m) + 1))
            b[:k] = a[:k] + 0.12 * b[:k]
            return tuple(x / np.linalg.norm(x, axis=1, keepdims=True) for x in (a, b))

        both = [pair(6), pair(8)]
        for spaces in (both, both[:1]):
            params = {
                "threshold": float(rng.choice([0.55, 0.75, 0.8])),
                "support": float(rng.choice([0, 0.3, 0.5])),
                "penalty": float(rng.choice([0, 0.05, 0.5])),
                "first_weight": 1 if len(spaces) == 1 else 0.75,
            }

            def edges(v, params=params):
                r = propose(v, **params)
                links = {(p["source"], p["target"]) for p in r["links"]}
                require(bool(links) == (r["status"] == "review"), "Abstention")
                return links

            want = reference(spaces, **params)
            require(edges(spaces) == want, "Reference")
            require(
                edges([(b, a) for a, b in spaces]) == {(j, i) for i, j in want},
                "Transposition",
            )
            p, q = rng.permutation(n), rng.permutation(m)
            require(
                {
                    (int(p[i]), int(q[j]))
                    for i, j in edges([(a[p], b[q]) for a, b in spaces])
                }
                == want,
                "Order dependence",
            )
            trials += 1
            reviews += bool(want)
    for k, v in (
        ("threshold", 0.5),
        ("support", True),
        ("support", float("nan")),
        ("penalty", -0.1),
        ("penalty", 1.01),
    ):
        try:
            propose(spaces, **(params | {k: v}))
        except ValueError:
            continue
        raise ValueError("Invalid gate accepted")
    return {
        "trials": trials,
        "review": reviews,
        "abstain": trials - reviews,
        "invalid": 5,
    }


def audit():
    report = read(trial.REPORT)
    require(report == scorer.score(), "Drift")
    pin = read(trial.PLAN)
    pred = read(trial.PRED)
    methods = set(pin["controls"]) | set(pin["arms"]) | set(pin["reference"])
    for key, panel in pred["panels"].items():
        app, _, view = key.split("/")
        counts = report["cells"][app + "/" + view]["methods"]
        require(
            set(counts) == methods
            and all(r["available"] == pin["views"][view] for r in counts.values()),
            "Population",
        )
        for a, b in (("stress-team", "no-support"), ("support-only", "fixed-local")):
            gated = panel["methods"][a]["links"]
            control = panel["methods"][b]["links"]
            require(
                gated == (control if len(control) >= 40 else []), "Changed assignments"
            )
    for locale, apps in trial.build.SOURCES.items():
        for name in methods:
            checks = report["verdicts"][locale][name]
            raw = [
                report["cells"][f"{app}/{v}"]["methods"][name]
                for app in apps
                for v in pin["views"]
            ]
            require(
                checks["low_rejected"]
                == sum(not m["accepted"] and m["available"] <= 32 for m in raw)
                and checks["high_kept"]
                == sum(bool(m["accepted"]) and m["available"] >= 48 for m in raw)
                and sum(m["loss"] for m in raw)
                == report["cells"][locale + "/pooled"]["methods"][name]["loss"],
                "Aggregate",
            )
    return {
        "report": digest(trial.REPORT),
        "adapter": digest(Path(__file__)),
        "methods": len(methods),
        "panels": len(pred["panels"]),
        "synthetic": invariants(),
    }


if __name__ == "__main__":
    with trial.build.study():
        print(json.dumps(audit(), sort_keys=True, indent=2))
