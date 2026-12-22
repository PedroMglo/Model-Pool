"""Post hoc conflict analysis only. Compare vetoes without reassignment."""

import json
from collections import Counter, defaultdict

import reciprocal_repeat as repeat
import reciprocal_score as score
import reciprocal_trial as trial
from check import HERE, LOCK, digest, require, verify
from squad_context import read


def review(path):
    report = read(path)
    require(
        report["receipt"]["predictions"] == digest(trial.PREDICTIONS)
        and report["plan"] == digest(trial.PLAN)
        and trial.plan() == read(trial.PLAN),
        "Study drift",
    )
    _, rows = trial.build.inventory()
    cases = read(trial.PREDICTIONS)["cases"]
    totals = defaultdict(lambda: defaultdict(Counter))
    errors = defaultdict(Counter)
    for app, i, view, left, right in trial.groups(rows):
        arms = cases.pop(f"{app}/{i}/{view}")
        edges = {k: set(map(tuple, v)) for k, v in arms.items()}
        proposed = edges["team-cost"]
        checks = {
            "margin": edges["margin"],
            "e5": edges["raw-e5"],
            "minilm": edges["raw-mini"],
            "either_single": edges["raw-e5"] | edges["raw-mini"],
            "both_singles": edges["raw-e5"] & edges["raw-mini"],
        }
        truth = {(k, right.index(x)) for k, x in enumerate(left) if x in right}
        for name, control in checks.items():
            kept = proposed & control
            removed = proposed - kept
            require(
                kept.isdisjoint(removed) and kept | removed == proposed, "Reassignment"
            )
            m = score.measure(score.actions(left, right, kept))
            totals[app, view][name].update(
                **{k: v for k, v in m.items() if k not in ("precision", "coverage")},
                lost=len(removed & truth),
                avoided=len(removed - truth),
            )
        for x, y in proposed - truth:
            errors[app, view].update(
                errors=1,
                missing=int(left[x] not in right),
                also_margin=int((x, y) in checks["margin"]),
                also_e5=int((x, y) in checks["e5"]),
                also_minilm=int((x, y) in checks["minilm"]),
            )
    require(not cases, "Cases")
    results = {}
    for (app, view), row in totals.items():
        before = report["results"][app][view]["methods"]["team-cost"]
        require(
            errors[app, view]["errors"] == before["wrong"]
            and errors[app, view]["missing"] == before["on_missing"],
            "Error counts",
        )
        for m in row.values():
            require(
                m["correct"] + m["lost"] == before["correct"]
                and m["wrong"] + m["avoided"] == before["wrong"],
                "Accounting",
            )
            m.update(saving=before["loss"] - m["loss"])
        results.setdefault(app, {})[view] = {"errors": errors[app, view], "veto": row}
    return results


def run():
    verify()
    second = HERE / "results/reciprocal-repeat.json"
    first = review(repeat.FIRST_REPORT)
    with repeat.study():
        other = review(second)
    return {
        "protocol": LOCK,
        "adapter": digest(HERE / "reciprocal_conflict.py"),
        "reports": [digest(repeat.FIRST_REPORT), digest(second)],
        "results": {**first, **other},
        "scope": "Post hoc. Require a second rule to agree with the cost team's link using the same two embedding spaces. Keep all abstentions. No reassignment or independent verification. Positive saving is a reduction in loss at a price of ten per wrong link. Views share sources. No selection.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
