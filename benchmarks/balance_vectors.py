"""Create independent, sealed MCP passage representations before any new matches."""

import fcntl
import sys
from contextlib import contextmanager
from unittest.mock import patch

import anchor_vectors as original
import reciprocal_vectors as build
from check import HERE, digest, require
from context_migration import check_install
from horizon_trial import save
from squad_context import read

ROOT = original.ROOT.parent / "alignment-balance"
PLAN = HERE / "balance-vectors-plan.json"
DELIVERY = HERE / "results/delivery-workeruid.json"
WHEEL = ROOT.parent / "workeruid/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
PRIOR = (*original.PRIOR, (original.PLAN, original.ROOT / "inputs"))
APPS = ["kbd", "clutter-1.0", "sssd"]


def pin():
    require(check_install(WHEEL, read(DELIVERY)["archive"]) == 56, "Installed package")
    plan = original.ORIGINAL()
    count = sum(len(read(p)["sources"]) for p, _ in PRIOR)
    require(count == 66, "Historical sources")
    plan.update(
        wheel=digest(WHEEL),
        excluded_catalogs=count,
        blocks=2,
        scope="Private offline MCP passage vectors. Three previously unused Portuguese catalogues. Remove historical overlap from both languages and ambiguous pairs. Per origin select 320 short pairs by hash. Independently ordered English and Portuguese lists. Two 80-source blocks with 80 additional target alternatives per block. Preview each batch, 16 inputs. CLI and PT/EN ask checks at first batch of each model, language and origin. 1200s shared wall budget. Seal before new matching. Compare regularized partial assignment and local controls for individual models and their combination. Only earlier archives may calibrate. Precommit decision rules before consuming these vectors.",
    )
    for name in (
        "balance_vectors.py",
        "anchor_vectors.py",
        "recovery_trial.py",
        "session_timing.py",
        "context_migration.py",
        "results/delivery-workeruid.json",
    ):
        plan["helpers"][name] = digest(HERE / name)
    return plan


@contextmanager
def study():
    with (ROOT / ".lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with patch.multiple(
            build,
            ROOT=ROOT,
            WORK=ROOT / "vectors",
            PLAN=PLAN,
            PRIOR=PRIOR,
            APPS=APPS,
            BLOCKS=2,
            JOBS=3,
            plan=pin,
        ):
            yield


if __name__ == "__main__":
    with study():
        if sys.argv[1:] == ["pin"]:
            save(PLAN, pin())
        elif sys.argv[1:] == ["run"]:
            build.run()
        else:
            raise SystemExit(2)
