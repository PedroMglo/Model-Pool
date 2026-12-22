"""Reconcile the frozen centered encoder transfer using only public aggregates."""

from unittest.mock import patch

import audited_records
from check import HERE, require

PLAN = HERE / "center-transfer-plan.json"
OUTPUT = HERE / "results/center-transfer.json"
APPS = ("grub", "system-config-printer", "gweather-locations")
PRIMARY = "e5-small-centered"


def records():
    with patch.multiple(audited_records, PLAN=PLAN, OUTPUT=OUTPUT, APPS=APPS):
        rows = list(audited_records.records())
    require(
        len(rows) == len({r.key for r in rows}) == 60, "Incomplete centered transfer"
    )
    return rows
