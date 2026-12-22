"""Confirm the secondary cost rule without retuning on three more catalogs."""

import json
import sys
from contextlib import contextmanager
from unittest.mock import patch

import reciprocal_score as score
import reciprocal_trial as trial
import reciprocal_vectors as build
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read

ROOT = build.ROOT.parent / "reciprocal-repeat"
WORK = ROOT / "vectors"
INDEX = HERE / "reciprocal-repeat-vectors-plan.json"
PLAN = HERE / "reciprocal-repeat-plan.json"
APPS = ["gnome-software", "binutils", "okular"]
PRIOR = (*build.PRIOR, (build.PLAN, build.ROOT / "inputs"))
FIRST = trial.PLAN
FIRST_REPORT = HERE / "results/reciprocal.json"
CANDIDATE = "team-cost"
DECISION = "Replicate secondary team-cost as primary. All parameters and controls identical. Require >=98% precision and >=50% source coverage on partial and complete in each application, no disjoint links and strictly lower partial loss per application than all six single variants, lexical and defer. Price ten per wrong, one per skipped available. Compare margin separately. Sparse lists are diagnostic. Do not promote."
base_index = build.plan
base_plan = trial.plan


def index_plan():
    pin = base_index()
    pin["scope"] += (
        " Exclude 30 prior applications. Bash had only 455 eligible short pairs in the first inventory, replaced by Binutils before encoding. No scored overlap with first cohort."
    )
    pin["replication"] = {
        "study": digest(FIRST),
        "report": digest(FIRST_REPORT),
        "adapter": digest(HERE / "reciprocal_repeat.py"),
        "scorer": digest(HERE / "reciprocal_score.py"),
        "decision": DECISION,
        "trial": digest(HERE / "reciprocal_trial.py"),
        "screened": digest(ROOT / "inputs/bash.mo"),
    }
    return pin


def repeat_plan():
    pin = base_plan()
    previous = read(FIRST)
    require(
        all(
            pin[k] == previous[k]
            for k in ("adapter", "views", "arms", "controls", "development", "design")
        ),
        "Changed rules",
    )
    pin["decision"] = DECISION
    return pin


@contextmanager
def study():
    with (
        patch.multiple(
            build,
            ROOT=ROOT,
            WORK=WORK,
            PLAN=INDEX,
            PRIOR=PRIOR,
            APPS=APPS,
            plan=index_plan,
        ),
        patch.multiple(
            trial,
            PLAN=PLAN,
            PREDICTIONS=ROOT / "predictions.json",
            RECEIPT=ROOT / "pairs.seal",
            plan=repeat_plan,
        ),
        patch.object(score, "TEAM", CANDIDATE),
    ):
        yield


def run(mode):
    with study():
        if mode == "pin":
            save(INDEX, index_plan())
        elif mode == "build":
            build.run()
        elif mode == "score":
            print(json.dumps(score.report(), indent=2, allow_nan=False))
        else:
            trial.main(mode)


if __name__ == "__main__":
    run(sys.argv[1])
