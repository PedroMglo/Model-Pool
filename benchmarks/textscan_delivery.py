"""Link a development package to the common installation and rollback checks."""

import argparse
import json
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import claimpath_check
import grantwatch_controls
import grantwatch_delivery as delivery
import linproof_check
import pairlimit_check
import pairnli_check
import rateproof_check
import roworder_check
import textscan_check as regression
import traceaudit_check
import workeruid_check
from check import HERE, digest, require
from clean_rehearsal import RESULTS, save
from delivery import read
from offline_trial import WHEEL

RECEIPT = RESULTS / "delivery-textscan.json"
INSTALL = RESULTS / "offline-textscan.json"
REBUILD = RESULTS / "rebuilt-textscan.json"
STORES = RESULTS / "stores-textscan.json"


@contextmanager
def revision():
    """Use the original delivery invariants with the new files and regression."""
    with patch.multiple(
        delivery,
        INSTALL=INSTALL,
        REBUILD=REBUILD,
        STORES=STORES,
        MATRIX=regression.MATRIX,
        SOURCE=regression.SOURCE,
        RECEIPT=RECEIPT,
        reuse_check=regression,
    ):
        yield


def create(folder):
    for name, target in (
        ("offline", INSTALL),
        ("rebuilt", REBUILD),
        ("store-probes", STORES),
    ):
        path = folder / (name + ".json")
        if not target.exists():
            save(target, read(path))
        require(digest(target) == digest(path), "Different installation evidence")
    with revision():
        pin = delivery.check(folder, folder / "wheels" / WHEEL)
        save(RECEIPT, pin)


def controls():
    with revision():
        result = grantwatch_controls.controls()
    if regression in (
        roworder_check,
        claimpath_check,
        pairnli_check,
        pairlimit_check,
        linproof_check,
        workeruid_check,
        rateproof_check,
        traceaudit_check,
    ):
        original = regression.read
        if regression is traceaudit_check:
            path = regression.REPORT
            fields = (
                "en-classify-analyze",
                "pt-verify-ask",
                "pt-ambiguous-analyze",
                "en-provider-ask",
            )
        elif regression is rateproof_check:
            path = regression.REPORT
            fields = ("steel-0", "steel-15", "tetouan-0", "tetouan-15")
        elif regression is workeruid_check:
            path = regression.REPORT
            fields = (
                "linproof-anonymous",
                "linproof-numeric",
                "workeruid-anonymous",
                "workeruid-numeric",
            )
        elif regression is linproof_check:
            path = regression.REPORT
            fields = ("0-0", "0-1", "22-0", "22-1")
        elif regression is pairlimit_check:
            path = regression.REPORT
            fields = ("en-cli", "pt-ask", "pt-edges", "en-many")
        elif regression is pairnli_check:
            path = regression.REPORT
            fields = ("en-cli", "pt-ask", "pt-overflow", "en-critical")
        elif regression is claimpath_check:
            path = regression.TRIALS["claimpath"]
            fields = ("pt-short", "en-excluded", "pt-unrelated", "en-separate")
        else:
            path = regression.TRIALS["roworder"]
            fields = ("short", "expanded", "literal", "missing")
        for field in fields:
            altered = deepcopy(original(path))
            altered["results" if regression is workeruid_check else "outcomes"][
                field
            ] = {"wrong": 1}
            with patch.object(
                regression,
                "read",
                lambda p, row=altered: row if p == path else original(p),
            ):
                try:
                    regression.check()
                except ValueError as exc:
                    result["rejected"][field] = str(exc)
                else:
                    raise ValueError(field)
        require(len(result["rejected"]) == 21, "Missed control")
        result["helpers"] = {
            k: digest(HERE / k)
            for k in (
                "textscan_delivery.py",
                "textscan_check.py",
                regression.__name__ + ".py",
                "grantwatch_stores.py",
                "clean_rehearsal.py",
            )
        }
        return result
    report = read(regression.REPORT)
    plan = read(regression.PLAN)
    for name, keys, value in (
        ("lost_critical_result", ("critical_results",), 783),
        ("lost_pt_request", ("calls", "ask_pt"), 127),
        ("false_hit", ("batches", "flores-en-0-miss", "matches"), 1),
        ("empty_match", ("batches", "tatoeba-pt-1-hit", "matches"), 0),
        ("unaccounted_cost", ("seconds", "critical", "total"), 0),
    ):
        altered = deepcopy(report)
        target = altered
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = value
        try:
            regression.verify_cases(altered, plan)
        except ValueError as exc:
            result["rejected"][name] = str(exc)
        else:
            raise ValueError(name)
    require(len(result["rejected"]) == 22, "Missed control")
    result["helpers"] = {
        k: digest(HERE / k)
        for k in (
            "textscan_delivery.py",
            "textscan_check.py",
            "grantwatch_stores.py",
            "clean_rehearsal.py",
        )
    }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installation", type=Path)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--controls", action="store_true")
    parser.add_argument(
        "--revision",
        choices=(
            "textscan",
            "roworder",
            "claimpath",
            "pairnli",
            "pairlimit",
            "linproof",
            "workeruid",
            "rateproof",
            "traceaudit",
        ),
        default="textscan",
    )
    args = parser.parse_args()
    if args.revision != "textscan":
        regression = {
            "roworder": roworder_check,
            "claimpath": claimpath_check,
            "pairnli": pairnli_check,
            "pairlimit": pairlimit_check,
            "linproof": linproof_check,
            "workeruid": workeruid_check,
            "rateproof": rateproof_check,
            "traceaudit": traceaudit_check,
        }[args.revision]
        RECEIPT = RESULTS / f"delivery-{args.revision}.json"
        INSTALL = RESULTS / f"offline-{args.revision}.json"
        REBUILD = RESULTS / f"rebuilt-{args.revision}.json"
        STORES = RESULTS / f"stores-{args.revision}.json"
    if args.installation:
        create(args.installation)
    with revision():
        pin = delivery.check(wheel=args.wheel)
    if args.controls:
        print(json.dumps(controls(), indent=2))
    else:
        print("Verified", pin["archive"])
