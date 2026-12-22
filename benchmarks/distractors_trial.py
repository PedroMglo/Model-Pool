"""Evaluate missing targets with and without unrelated same-application candidates."""

from unittest.mock import patch

import adaptive_trial as study
from check import HERE, digest, require

from model_pool_mcp.qualification import seal

ROOT = study.ROOT.parent / "distractors"
NAMES = ["gnome-connections", "gettext-runtime", "keditbookmarks"]
PLAN = HERE / "distractors-plan.json"
PRIOR = (*study.PRIOR, (study.PLAN, study.ROOT / "inputs"))
WORK = ROOT / "predictions"
ORIGINAL = study.runner.groups
BASE = study.freeze
INVENTORY = study.inventory
SUMMARY = study.runner.summary


def groups(rows):
    # The runner uses "complete" as the primary view's file tag.
    reserve = len(rows) // 6
    ordered = sorted(rows, key=lambda x: seal(["reserve", x]))
    extras = ordered[:reserve]
    left = sorted(ordered[reserve:])
    good = sorted(left, key=lambda x: seal(["target", x]))
    drop = set(good[4::5][:reserve])
    require(len(drop) == reserve > 0 and len(left) <= 128, "Population")
    kept = [x for x in good if x not in drop]
    candidates = sorted(kept + extras, key=lambda x: seal(["target", x]))
    require(
        len(candidates) == len(left) and set(kept) == set(candidates) & set(left),
        "Cardinality",
    )
    yield "complete", 0, left, candidates
    yield "missing", 0, left, kept


def inventory():
    with patch.object(study.runner, "groups", ORIGINAL):
        specs, items = INVENTORY()
    for name, rows in items.items():
        spec = specs[name]
        views = list(groups(rows))
        n = len(views[0][2])
        spec["partition"] = seal(views)
        spec["counts"].update(eligible=n, distractors=len(rows) - n)
        spec["available"] = len(views[1][3])
    return specs, items


def freeze():
    with patch.object(study.runner, "groups", ORIGINAL):
        pin = BASE()
    pin["helpers"].update(
        {
            p.name: digest(p)
            for p in (HERE / "distractors_trial.py", HERE / "adaptive-plan.json")
        }
    )
    pin["method"] = (
        "All eight arms unchanged from adaptive-plan.json. Exclude texts on either side from fifteen prior catalogs. "
        "Reserve floor(N/6) translations within each application by hash before forming blocks. Omit the same number of true translations at positions 4,9,... (zero based). "
        "Primary results (file tag complete) have equal source and target list lengths after adding the reserved translations, ordered by the same target hash. "
        "Diagnostics (tag missing) remove only these distractors. Denominators use only source rows and targets with a true partner. "
        "One wrong match costs ten, an omitted available match one and a correct refusal zero. Additional sensitivity prices 1,5,20 rescore fixed links. "
        "Use adaptive at price 10. Separate network namespace per application, potentially concurrent. Rotate arms. Audit every model block in PT, EN and CLI. "
        "Run the equal-length view first. No warm-up inference from the second condition. Compare precision, coverage, loss, false links on absent sources and links to unrelated targets. No extra replications from diagnostics."
    )
    pin["audit"] = (
        "Discovery, preview, denial controls and parity as in adaptive-plan.json. Include both views and all controls in the case budget. One stdio session per application."
    )
    return pin


def summary(rows, with_model):
    metrics, hits, errors = SUMMARY(rows, with_model)
    available = decoys = paired = 0
    for left, right, row in rows:
        possible = set(left) & set(right)
        available += len(possible)
        for i, j in row["links"]:
            if right[j] not in possible:
                decoys += 1
                paired += left[i] not in possible
    require(
        0 < available <= metrics["targets"] and decoys <= metrics["false_links"],
        "Targets",
    )
    metrics.update(
        candidates=metrics["targets"],
        targets=available,
        links_to_distractors=decoys,
        absent_to_distractors=paired,
        recall=metrics["correct"] / available,
        f1=2 * metrics["correct"] / (metrics["accepted"] + available),
    )
    return metrics, hits, errors


if __name__ == "__main__":
    with (
        patch.multiple(
            study,
            ROOT=ROOT,
            WORK=WORK,
            NAMES=NAMES,
            PLAN=PLAN,
            PRIOR=PRIOR,
            inventory=inventory,
            freeze=freeze,
        ),
        patch.multiple(study.runner, groups=groups, summary=summary),
    ):
        study.main()
