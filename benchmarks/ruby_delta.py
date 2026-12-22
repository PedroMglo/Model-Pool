"""Audit only the sealed Ruby top-16 and reordering trials."""

import json
from pathlib import Path
from unittest.mock import patch

import coir_errors
from check import HERE, digest


def audit():
    results = {}
    for name, tag in [
        ("ruby", "CodeSearchNet.ruby"),
        ("ruby-ccr", "CodeSearchNet-ccr.ruby"),
    ]:
        with (
            patch.object(coir_errors, "TAG", tag),
            patch.object(coir_errors, "REPORT", HERE / f"results/r04-{name}.json"),
            patch.object(coir_errors, "ROOT", coir_errors.DATA / "reordered" / tag),
        ):
            results[tag] = coir_errors.audit()
    return {"adapter": digest(Path(__file__)), "trials": results}


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
