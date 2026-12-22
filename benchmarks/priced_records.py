"""Reuse the held-out evidence checks without importing any inference tools."""

from unittest.mock import patch

import audited_records
from check import HERE, require

PLAN = HERE / "priced-validation-plan.json"
OUTPUT = HERE / "results/priced-pairs.json"
APPS = ("glib20", "fwupd", "pulseaudio")


def records():
    with patch.multiple(audited_records, PLAN=PLAN, OUTPUT=OUTPUT, APPS=APPS):
        rows = list(audited_records.records())
    require(
        len(rows) == 60 and len({r.key for r in rows}) == 60, "Incomplete price trial"
    )
    return rows
