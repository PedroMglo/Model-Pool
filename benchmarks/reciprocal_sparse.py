"""Remove only the batch-level veto, then ask what the pair-level checks recover."""

import json
from collections import Counter, defaultdict

import reciprocal_repeat as repeat
import reciprocal_score as score
import reciprocal_trial as trial
from check import HERE, LOCK, digest, require
from squad_context import read

from examples import reciprocal_match as matching


def evaluate(path):
    report = read(path)
    pin = trial.plan()
    require(
        pin == read(trial.PLAN)
        and report["plan"] == digest(trial.PLAN)
        and report["receipt"]["predictions"] == digest(trial.PREDICTIONS),
        "Receipt",
    )
    _, rows = trial.build.inventory()
    index, meta = trial.index(rows)
    require(meta == report["index"], "Build")
    cases = read(trial.PREDICTIONS)["cases"]
    totals = defaultdict(lambda: defaultdict(Counter))
    for app, i, view, left, right in trial.groups(rows):
        if view not in ("disjoint", "sparse"):
            continue
        arms = cases[f"{app}/{i}/{view}"]
        matrices = {}
        for model in trial.MODELS:
            a, b = (
                [index[app, side, model, key] for key in keys]
                for side, keys in enumerate((left, right))
            )
            matrices[model] = [trial._cosines(x, b) for x in a]
        for arm, params in pin["arms"].items():
            if not arm.endswith("-cost"):
                continue
            strengths = matching.strengths(
                matching.combine(matrices, params["share"]),
                params["temperature"],
                params["null"],
            )
            pairs = {p for p, v in strengths.items() if v >= params["cutoff"]}
            require(
                not arms[arm] and len(pairs) < 30 and params["eighths"] == 3,
                "Expected whole-list veto",
            )
            options = (
                {
                    "ungated": pairs,
                    "consensus": pairs & set(map(tuple, arms["consensus"])),
                }
                if arm == "team-cost"
                else {"ungated": pairs}
            )
            for method, edges in options.items():
                m = score.measure(score.actions(left, right, edges))
                for key in (app, "pooled"):
                    totals[key, view][arm + "/" + method].update(
                        **{
                            k: v
                            for k, v in m.items()
                            if k not in ("precision", "coverage")
                        }
                    )
    results = {}
    for (app, view), row in totals.items():
        results.setdefault(app, {})[view] = row
    return results


def run():
    second = HERE / "results/reciprocal-repeat.json"
    first = evaluate(repeat.FIRST_REPORT)
    with repeat.study():
        other = evaluate(second)
    return {
        "protocol": LOCK,
        "adapter": digest(HERE / "reciprocal_sparse.py"),
        "reports": [digest(repeat.FIRST_REPORT), digest(second)],
        "first": first,
        "repeat": other,
        "scope": "Post hoc. Only sparse and disjoint. Within each encoder and pair drop the 30-link requirement, holding all pair scores and thresholds fixed. A further diagnostic intersects recovered team links with raw strict consensus. No new inferences or independent origins. Coverage denominator is sources. Abstention on every source costs 144 on pooled sparse and zero on disjoint for each cohort.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
