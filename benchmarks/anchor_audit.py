"""Independent numerical checks and post hoc fixed-threshold ablations."""

import json
from collections import defaultdict
from statistics import median

import anchor_score as score
import anchor_trial as t
import numpy as np
from check import HERE, digest, require
from squad_context import read

from examples import anchor_pairs as consumer


def synthetic():
    rng = np.random.default_rng(42)

    def sample(n):
        a = rng.normal(size=(n, 17))
        return a / np.linalg.norm(a, axis=1)[:, None]

    comparisons = 0
    for h, w in ((8, 8), (13, 14), (17, 11)):
        x = sample(h)
        y = sample(w)
        count = min(h, w, 10)
        seeds = [(k, count - 1 - k) for k in range(count)]
        got = consumer.neighbourhood(x, y, seeds)

        def unit(a):
            residual = a - a.mean(axis=0)
            return residual / np.linalg.norm(residual, axis=1)[:, None]

        left, right = unit(x), unit(y)
        for i, j in np.ndindex(h, w):
            pairs = [(p, q) for p, q in seeds if p != i and q != j]
            l = np.array([left[i] @ left[p] for p, _ in pairs])
            r = np.array([right[j] @ right[q] for _, q in pairs])
            expected = l @ r / np.linalg.norm(l) / np.linalg.norm(r)
            require(abs(got[i, j] - expected) < 1e-10, "Anchor self-support")
            comparisons += 1
    bad = [
        lambda: consumer.neighbourhood(x, y, seeds[:7]),
        lambda: consumer.neighbourhood(x, y, seeds + [(0, 10)]),
        lambda: consumer.neighbourhood(x, y, seeds + [(12, 0)]),
        lambda: consumer.neighbourhood(x, y, seeds + [(17, 10)]),
        lambda: consumer.scores([(x, y), (x[:-1], y)], weight=0.25),
        lambda: consumer.scores([(x, y)], weight=True),
        lambda: consumer.scores([(x, y)], weight=float("nan")),
        lambda: consumer.scores([(x, y * 3)], weight=0.25),
        lambda: consumer.scores([(x, x[[0] * 8])], weight=0.25),
    ]
    for probe in bad:
        try:
            probe()
        except ValueError:
            continue
        raise AssertionError("Invalid input accepted")
    return {"endpoint_comparisons": comparisons, "invalid_inputs_rejected": len(bad)}


def timings():
    costs = defaultdict(list)
    for i in range(180):
        row = read(t.index.build.task_path(i))
        require(
            row["calls"] in (1, 4) and row["seconds"] >= row["analyze_seconds"], "Batch"
        )
        costs[row["result"]["representation_id"].split("@")[0]].append(
            row["analyze_seconds"]
        )
    require(
        len(costs) == 2 and all(len(v) == 90 for v in costs.values()), "Batch coverage"
    )
    return {
        name: {"median": median(v) * 1000, "p95": sorted(v)[85] * 1000}
        for name, v in costs.items()
    }


def audit():
    tests = synthetic()
    require(score.score() == read(t.RESULT), "Scoring drift")
    pred = read(t.PRED)["outputs"]
    arms = read(t.PLAN)["arms"]
    _, rows = t.index.build.inventory()
    values, _ = t.prior.index(rows)
    cases = defaultdict(lambda: defaultdict(list))
    comparisons = 0
    for app, block, view, x, y in t.prior.groups(rows):
        frozen = pred[f"{app}/{block}/{view}"]["arms"]
        space = t.dev.old.space(values, app, x, y)
        for family in t.dev.GROUPS:
            base = f"coverage-{family}-"
            with_weight = arms[base + "context"]["params"]["weight"]
            for version in ("plain", "context"):
                arm = arms[base + version]
                inputs = [space[m] for m in arm["models"]]
                params = arm["params"]
                original, anchors = consumer.propose(inputs, **params)
                record = frozen[base + version]
                require(
                    original == list(map(tuple, record["links"]))
                    and anchors == list(map(tuple, record["anchors"])),
                    "Changed links",
                )
                # Reverse one list, cyclically shift the other. Relabel after matching.
                shuffled = [(l[::-1], r[7:] + r[:7]) for l, r in inputs]
                permuted, support = consumer.propose(shuffled, **params)
                for observed, expected in ((permuted, original), (support, anchors)):
                    require(
                        sorted((len(x) - 1 - i, (j + 7) % len(y)) for i, j in observed)
                        == expected,
                        "Position dependence",
                    )
                comparisons += 1
                results = {}
                for label, w in (("plain", 0), ("context", with_weight)):
                    links, _ = consumer.propose(inputs, **(params | {"weight": w}))
                    results[label] = score.evaluate.actions(x, y, links)
                for name in (app, "all"):
                    key = f"{name}/{view}/{family}/{version}"
                    for label, actions in results.items():
                        cases[key][label].extend(actions)
    require(comparisons == 144 and len(cases) == 96, "Missing ablation")
    return {
        "report": digest(t.RESULT),
        "audit": digest(HERE / "anchor_audit.py"),
        "synthetic": tests,
        "analyze_ms": timings(),
        "permutations": comparisons,
        "comparisons": {
            key: score.assess(v, primary="context") for key, v in cases.items()
        },
        "scope": "Post hoc. Last part of key names which thresholds were fixed. Only the neighbourhood weight changes within each comparison. No additional inference, calibration or independent replication.",
    }


if __name__ == "__main__":
    with t.index.study():
        print(json.dumps(audit(), allow_nan=False, sort_keys=True, indent=2))
