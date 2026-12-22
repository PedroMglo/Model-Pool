"""Prospective repeat of a simplified scoring arm. Keep the first trial immutable."""

import fcntl
import json
import sys
from contextlib import contextmanager
from unittest.mock import patch

import balance_replication_score as score
import balance_trial as trial
import balance_vectors as index
from check import HERE, digest, require
from context_migration import check_install
from horizon_trial import save
from squad_context import read

ROOT = index.ROOT.parent / "alignment-repeat"
INDEX = HERE / "balance-repeat-vectors-plan.json"
PLAN = HERE / "balance-repeat-plan.json"
REPORT = HERE / "results/balance-repeat.json"
FIRST = trial.PLAN
FIRST_REPORT = trial.REPORT
APPS = ["rpm", "rygel", "abrt", "dconf-editor", "gnome-color-manager", "bison"]
PRIOR = (*index.PRIOR, (index.PLAN, index.ROOT / "inputs"))
DESIGN = trial.design
PRIMARY = "fixed-local"


def pin():
    require(
        check_install(index.WHEEL, read(index.DELIVERY)["archive"]) == 56, "Package"
    )
    spec = index.original.ORIGINAL()
    count = sum(len(read(p)["sources"]) for p, _ in PRIOR)
    require(count == 69 and read(FIRST_REPORT)["plan"] == digest(FIRST), "History")
    require(set(spec["sources"]) == set(APPS) and len(APPS) == 6, "New applications")
    spec.update(
        wheel=digest(index.WHEEL),
        excluded_catalogs=count,
        blocks=1,
        first=digest(FIRST_REPORT),
        primary=PRIMARY,
        scope="Replicate fixed-local selected after the first balance trial. All thresholds and weights unchanged. Six new catalogs, one 80-source block with 80 additional target alternatives per application, disjoint from prior inventories in both languages. Same budget and views. Observe the first batch per model, language and origin with CLI and PT/EN ask. Seal representations before computing links. Add both single-model controls at the primary local parameters. No retuning.",
    )
    for name in (
        "balance_repeat.py",
        "balance_replication_score.py",
        "balance_vectors.py",
        "balance_trial.py",
        "balance_score.py",
        "anchor_vectors.py",
        "context_migration.py",
        "results/delivery-workeruid.json",
    ):
        spec["helpers"][name] = digest(HERE / name)
    return spec


def design():
    spec = DESIGN()
    first = read(FIRST)
    require(
        all(
            spec[k] == first[k]
            for k in ("arms", "baselines", "controls", "development", "views")
        ),
        "Changed methods",
    )
    settings = first["arms"][PRIMARY]["params"]
    for single in ("e5", "mini"):
        spec["arms"]["matched-" + single] = {
            "models": first["arms"]["balanced-" + single]["models"],
            "params": settings | {"first_weight": 1},
        }
    spec.update(
        first=digest(FIRST_REPORT),
        decision="Primary fixed-local, previously best aggregate partial loss. For each of six origins require strictly lower loss than every other choice, >=98% precision, >=50% coverage and loss <=0.5/source in complete and partial. Require zero disjoint proposals. Same 10:1 cost. Report sparse stress separately. No promotion or tuning.",
        design="One block per application. Identical 31 controls and methods from the original study, plus the two single encoders with the same local gate as the primary. No hidden keys, reference or overlap given to consumer.",
    )
    return spec


@contextmanager
def study():
    with (ROOT / ".lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with (
            patch.multiple(
                index.build,
                ROOT=ROOT,
                WORK=ROOT / "vectors",
                PLAN=INDEX,
                PRIOR=PRIOR,
                APPS=APPS,
                BLOCKS=1,
                JOBS=3,
                plan=pin,
            ),
            patch.multiple(index, PLAN=INDEX, APPS=APPS, pin=pin),
            patch.multiple(
                trial,
                PLAN=PLAN,
                PRIMARY=PRIMARY,
                design=design,
                PRED=ROOT / "predictions.json",
                SEAL=ROOT / "pairs.seal",
            ),
        ):
            yield


if __name__ == "__main__":
    with study():
        (action,) = sys.argv[1:]
        if action == "pin":
            save(INDEX, pin())
        elif action == "build":
            index.build.run()
        elif action == "design":
            save(PLAN, design())
        elif action == "predict":
            trial.predict()
        elif action == "score":
            print(json.dumps(score.score(), sort_keys=True, indent=2, allow_nan=False))
        else:
            raise SystemExit(2)
