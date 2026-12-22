"""Negative controls for the clean installation. Change only in-memory copies."""

import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import grantwatch_delivery as grant
from check import digest, require
from delivery import read


def controls():
    receipt = grant.check()
    original = [read(p) for p in (grant.INSTALL, grant.REBUILD, grant.MATRIX)]
    errors = {}

    def reject(name, fn, *args):
        try:
            fn(*args)
        except ValueError as exc:
            errors[name] = str(exc)
        else:
            raise AssertionError(name)

    for name, pos, path, value in (
        ("network", 0, "different_namespace", False),
        ("route", 0, "before_and_after.ipv4_routes", 1),
        ("dependencies", 0, "installation.dependencies", 129),
        ("inventory", 0, "rehearsal.verified_wheels_before_and_after", 129),
        ("rollback", 0, "installation.rollback.wheel", receipt["archive"]),
        ("store", 0, "installation.candidate.engine", "incorrect"),
        ("tests", 0, "installation.tests", 624),
        ("cli", 0, "installation.candidate.legacy_cli", False),
        ("stdio", 0, "installation.candidate.stdio.contracts", 34),
        ("rebuild", 1, "wheels", [receipt["archive"], "other"]),
        ("seeds", 1, "seeds", [1, 1]),
        ("matrix", 2, "profiles.full.wheel", "other"),
    ):
        reports = deepcopy(original)
        target = reports[pos]
        *keys, key = path.split(".")
        for part in keys:
            target = target[part]
        target[key] = value
        reject(name, grant.compare_reports, *reports)

    for section in ("package", "contents", "motor_tests", "ci", "cross_checks"):
        changed = deepcopy(receipt)
        changed[section][next(iter(changed[section]))] = "incorrect"
        with patch.object(
            grant,
            "read",
            lambda p, current=changed: current if p == grant.RECEIPT else read(p),
        ):
            reject(section, grant.check)
    require(len(errors) == 17, "Control count")
    return {
        "adapter": digest(Path(__file__)),
        "receipt": digest(grant.RECEIPT),
        "rejected": errors,
        "scope": "One mutation per trial on copies in memory. Assumes trusted reference files.",
    }


if __name__ == "__main__":
    print(json.dumps(controls(), indent=2))
