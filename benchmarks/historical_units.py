"""Verify the old diagnostic when its recorded checkout and import roots differ."""

import json
from pathlib import Path

import units_diagnostic as diagnostic
from check import HERE, digest, require

from model_pool_mcp import quantities


def check():
    archived = HERE / "results/units-diagnostic.json"
    expected = json.loads(archived.read_text())
    actual = diagnostic.score()
    # The pinned diagnostic always fingerprints the checkout by relative path,
    # even when the code used by the experiment came from an archived package.
    require(
        actual.pop("guard") == digest(HERE.parent / "src/model_pool_mcp/quantities.py"),
        "Checkout path",
    )
    require(
        diagnostic._values is quantities._values
        and digest(Path(quantities.__file__)) == expected.pop("guard"),
        "Original comparator required",
    )
    require(actual == expected, "Historical diagnostic mismatch")
    return {
        "report": digest(archived),
        "comparator": digest(Path(quantities.__file__)),
        "verified": True,
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
