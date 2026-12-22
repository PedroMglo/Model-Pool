"""Two operating points. Infer a list's route only from initial proposals."""

import json
from collections import Counter

import centering_dev as dev
from check import HERE, LOCK, digest, require
from squad_context import read

from examples import centered_pairs
from examples.reciprocal_match import match
from model_pool_mcp.qualification import seal

SPLIT = HERE / "results/centering-split.json"
BASELINE = read(dev.prior.PLAN)["arms"]
ROUTES = {"e5": "e5-small-cost", "mini": "paraphrase-minilm-cost", "team": "team-cost"}


def route(initial):
    return "dense" if initial else "sparse"


def fit(data):
    candidates = {}
    for regime, views in [
        ("dense", {"complete", "partial"}),
        ("sparse", {"sparse", "disjoint"}),
    ]:
        subset = [item for item in data if item[0][1] in views]
        choices = {label: [] for label in ROUTES}
        for center in (False, True):
            prepared = dev.prepare(subset, center)
            for label, weights in dev.WEIGHTS.items():
                scores = [
                    r
                    for w in weights
                    for p in dev.POWERS
                    for r in dev.grid(prepared, center, w, p)
                ]
                choices[label].append(min(scores, key=dev.key))
        candidates[regime] = {k: min(v, key=dev.key) for k, v in choices.items()}
    return candidates


def report():
    data = list(dev.archived(dev.repeat.FIRST_REPORT))
    with dev.repeat.study():
        data.extend(dev.archived(HERE / "results/reciprocal-repeat.json"))
    require(len(data) == 72, "Archive")
    candidates = fit(data)
    outcome = {}
    for label, control in ROUTES.items():
        by_group = {}
        usage = Counter()
        for (app, view), y, spaces in data:
            matrices = {
                k: centered_pairs.cosine(*v, centered=False).tolist()
                for k, v in spaces.items()
                if label == "team" or (k == dev.A) == (label == "e5")
            }
            regime = route(match(matrices, **BASELINE[control]))
            usage[view + "/" + regime] += 1
            links = centered_pairs.match(spaces, **candidates[regime][label]["params"])
            by_group.setdefault(app + "/" + view, Counter()).update(
                dev.prior.dev.counts(y, links)
            )
        total = Counter()
        for r in by_group.values():
            total.update(r)
        outcome[label] = {
            "totals": total,
            "route_counts": usage,
            "failed": [k for k, r in by_group.items() if dev.prior.dev.failure(r)],
            "groups": seal(by_group),
        }
    return {
        "protocol": LOCK,
        "development": digest(dev.DEV),
        "programs": {
            k: digest(HERE / k)
            for k in (
                "centering_split.py",
                "../examples/reciprocal_match.py",
                "reciprocal-plan.json",
                "reciprocal_dev.py",
            )
        },
        "rules": candidates,
        "replay": outcome,
        "scope": "Post hoc. Parameters fitted separately on known dense and sparse training views. Re-evaluate without supplying the view: use the previous cost rule's observed nonempty output (at least 30 proposals) to choose the dense rule, otherwise the sparse rule. Never reuse its links. Each single routes on its own scores. No other encoder allowed in the single paths.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
