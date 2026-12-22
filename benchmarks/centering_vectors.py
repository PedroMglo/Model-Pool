"""Private new application cohort for list-centering research."""

import sys
from contextlib import contextmanager
from unittest.mock import patch

import reciprocal_repeat as repeat
import reciprocal_vectors as build
from check import HERE, digest
from horizon_trial import save

ROOT = build.ROOT.parent / "centering"
INDEX = HERE / "centering-vectors-plan.json"
APPS = ["e2fsprogs", "libvirt", "gnome-control-center-2.0"]
PRIOR = (*repeat.PRIOR, (repeat.INDEX, repeat.ROOT / "inputs"))
base_plan = build.plan


def index_plan():
    pin = base_plan()
    pin["scope"] = pin["scope"].replace("27 earlier", "33 earlier")
    pin["study"] = {
        "screened": digest(ROOT / "inputs/exiv2.mo"),
        "reason": "Excluded exiv2 with locale pt_PT before encoding. Reuse earlier pt-only filter for all arms.",
        "adapter": digest(HERE / "centering_vectors.py"),
        "delivery": digest(HERE / "results/delivery-reciprocal.json"),
        "objective": "Test pair-level abstention and language-wise centering on held-out lists with sparse, disjoint, partial and complete views. Only build the index now. Choose parameters on archived vectors from the previous six applications and pin decision rules before reading the new vectors or scoring.",
    }
    return pin


@contextmanager
def study():
    with patch.multiple(
        build,
        ROOT=ROOT,
        WORK=ROOT / "vectors",
        PLAN=INDEX,
        PRIOR=PRIOR,
        APPS=APPS,
        plan=index_plan,
    ):
        yield


if __name__ == "__main__":
    with study():
        if sys.argv[1] == "pin":
            save(INDEX, index_plan())
        elif sys.argv[1] == "run":
            build.run()
        else:
            raise SystemExit(2)
