"""Independently recompute the cost-weighted links and recount sealed controls."""

import json
import math
from collections import Counter, defaultdict

import reciprocal_repeat as repeat
import reciprocal_score as score
import reciprocal_trial as trial
from check import HERE, LOCK, digest, require
from squad_context import read


def cos(a, b):
    return math.fsum(x * y for x, y in zip(a, b, strict=True)) / (
        math.hypot(*a) * math.hypot(*b)
    )


def confirm(matrix):
    # Equivalent product of two normalized exponentials. No winner shortcut,
    # null and every competitor stay in both denominators.
    mass = [[math.exp(100 * x) for x in row] for row in matrix]
    empty = math.exp(-15)
    rows = [math.fsum(row) + empty for row in mass]
    cols = [math.fsum(col) + empty for col in zip(*mass, strict=True)]
    accepted = {
        (i, j)
        for i, row in enumerate(mass)
        for j, x in enumerate(row)
        if x * x >= 0.9 * rows[i] * cols[j]
    }
    return accepted if len(accepted) >= 30 else set()


def verify_candidate(values, name, left, right):
    a, b = trial.MODELS
    return confirm(
        [
            [
                2.25 * (cos(values[name, 0, a, i], values[name, 1, a, j]) - 0.8)
                + 0.25 * (cos(values[name, 0, b, i], values[name, 1, b, j]) - 0.45)
                for j in right
            ]
            for i in left
        ]
    )


def recount(name):
    pin = read(trial.PLAN)
    report = read(HERE / "results" / f"{name}.json")
    require(
        pin == trial.plan()
        and report["plan"] == digest(trial.PLAN)
        and report["receipt"] == read(trial.RECEIPT)
        and report["receipt"]["predictions"] == digest(trial.PREDICTIONS)
        and pin["arms"]["team-cost"]
        == {
            "share": 75,
            "temperature": 0.01,
            "null": -0.15,
            "cutoff": 0.9,
            "eighths": 3,
        },
        "Trial changed",
    )
    _, rows = trial.build.inventory()
    values, meta = trial.index(rows)
    require(meta == report["index"], "Cost")
    cases = read(trial.PREDICTIONS)["cases"]
    stats = defaultdict(Counter)
    paired = defaultdict(Counter)
    texts = set()
    for app, i, view, left, right in trial.groups(rows):
        arms = cases.pop(f"{app}/{i}/{view}")
        truth = {(k, right.index(x)) for k, x in enumerate(left) if x in right}
        expected = {k for k, _ in truth}
        texts.update(
            rows[app][x][s].casefold()
            for s, column in enumerate((left, right))
            for x in column
        )
        candidate = verify_candidate(values, app, left, right)
        require(
            candidate == set(map(tuple, arms["team-cost"])), "Independent reproduction"
        )
        singles = set()
        for arm, links in arms.items():
            edges = set(map(tuple, links))
            chosen = {x for x, _ in edges}
            require(
                len(links) == len(edges) == len(chosen) == len({j for _, j in edges}),
                "Pair collisions",
            )
            if arm in score.SINGLES:
                singles.update(edges)
            for key in (app, "pooled"):
                stats[key, view, arm].update(
                    correct=len(edges & truth),
                    accepted=len(edges),
                    wrong=len(edges - truth),
                    on_missing=len(chosen - expected),
                    skipped=len(expected - chosen),
                    available=len(truth),
                    sources=len(left),
                    loss=10 * len(edges - truth) + len(expected - chosen),
                )
        c = paired[app, view]
        c.update(
            unique=len((candidate & truth) - singles),
            missed=len((singles & truth) - candidate),
            verified=len(candidate),
            blocks=1,
        )
    require(not cases, "Unexpected case")
    for (app, view, arm), counts in stats.items():
        metrics = report["results"][app][view]["methods"][arm]
        require(all(metrics[k] == v for k, v in counts.items()), "Recount")
    comparison = {}
    for (app, view), row in paired.items():
        candidate = stats[app, view, "team-cost"]
        alt = {k: stats[app, view, k]["loss"] for k in score.SINGLES}
        best = min(alt.values())
        comparison.setdefault(app, {})[view] = {
            **row,
            "best_singles": sorted(k for k, v in alt.items() if v == best),
            "saving": best - candidate["loss"],
            "vs_margin": stats[app, view, "margin"]["loss"] - candidate["loss"],
        }
    return {
        "report": digest(HERE / "results" / f"{name}.json"),
        "checked_groups": len(stats),
        "comparisons": comparison,
    }, texts


def audit():
    first, a = recount("reciprocal")
    with repeat.study():
        second, b = recount("reciprocal-repeat")
    require(a.isdisjoint(b), "Repeated text")
    return {
        "protocol": LOCK,
        "adapter": digest(HERE / "reciprocal_audit.py"),
        "first": first,
        "repeat": second,
        "shared_casefolded_texts": 0,
        "scope": "Independent arithmetic from the same sealed MCP vectors for team-cost only. Check all control counts by set difference against the same catalogue keys. Unique and missed use the union of six singles. Saving is the best single loss minus team-cost. This audit cannot verify the translations themselves or establish independence of applications.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
