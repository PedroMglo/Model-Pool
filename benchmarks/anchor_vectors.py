"""Paired passage index only. No proposal or scoring during the MCP run."""

import fcntl
import sys
from contextlib import contextmanager
from unittest.mock import patch

import reciprocal_vectors as build
import recovery_trial as history
from check import HERE, digest, require
from context_migration import check_install
from horizon_trial import save
from squad_context import read

ROOT = build.ROOT.parent / "anchor-pairs"
PLAN = HERE / "anchor-vectors-plan.json"
DELIVERY = HERE / "results/delivery-roworder.json"
WHEEL = ROOT.parent / "roworder/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
PRIOR = (*history.HISTORY, (history.PLAN, history.ROOT / "inputs"))
APPS = ["bfd", "gvfs", "PackageKit"]
ORIGINAL = build.plan


def pin():
    require(check_install(WHEEL, read(DELIVERY)["archive"]) == 56, "Installed package")
    plan = ORIGINAL()
    count = sum(len(read(p)["sources"]) for p, _ in PRIOR)
    require(count == 63, "History")
    plan.update(
        wheel=digest(WHEEL),
        excluded_catalogs=count,
        blocks=2,
        scope="Build only. Three installed Portuguese UI catalogs. Deduplicate both languages across the selected catalogs and remove matches to prior inventories. Select 320 short pairs per origin by hash. Independently ordered 160 English and 320 Portuguese texts per origin, 16 per batch per encoder. Verify preview, PT and EN ask and CLI on first batch per encoder, side and origin. Equal budget, no retries. Record wall time and charge per-model analyze costs. Seal all MCP results before reading vectors. Choose matching rules only on previous archives. Test a consumer using shared high-confidence pairs to compare neighbourhoods, against individual models, a plain blend, lexical and abstention. Freeze configuration and controls before computing any new matches.",
    )
    for key in (
        "anchor_vectors.py",
        "recovery_trial.py",
        "session_timing.py",
        "context_migration.py",
        "results/delivery-roworder.json",
    ):
        plan["helpers"][key] = digest(HERE / key)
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
