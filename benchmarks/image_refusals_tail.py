"""Resume the two unattempted cases with the project's pinned image dependency."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch

import image_refusals as study
from check import HERE, digest, require

from model_pool_mcp.qualification import seal
from model_pool_mcp.vision import Image

ROOT = study.ROOT.parent / "visual/remaining"
PLAN = HERE / "image-refusals-tail-plan.json"
SOURCE = study.population
PRIOR = study.PLAN
FIRST = study.ROOT
BASE = study.receipt


def remaining():
    rows = SOURCE()
    require(
        digest(FIRST / "case-0.jpg") == rows[0][1]
        and not list(FIRST.glob("*.json"))
        and not (FIRST / "case-1.jpg").exists()
        and len(rows) == 3
        and len({v for _, v, _ in rows}) == 3,
        "Interrupted attempt",
    )
    return rows[1:]


def receipt():
    report = BASE()
    original = json.loads(PRIOR.read_text())
    log = FIRST.parent / "images.log"
    require(
        "ValueError: Worker cost" in log.read_text()
        and report["engine"] != original["engine"]
        and original["population"] == seal(SOURCE())
        and report["population"] == seal(remaining())
        and report["cases"] == 2
        and Image.__version__ == "11.3.0",
        "Resume conditions",
    )
    for k in (
        "helpers",
        "adapter",
        "version",
        "policy",
        "case_seconds",
        "prompts",
        "network",
        "protocol",
    ):
        require(report[k] == original[k], "Conditions changed")
    return {
        **report,
        "continuation": digest(Path(__file__)),
        "initial_plan": digest(PRIOR),
        "interruption": digest(log),
        "image_dependency": Image.__version__,
        "scope": "Original diagnostic stopped at case 0 on cost assertion. Missing Pillow in the validator. Responses unavailable. No retry or credit. Only the two never attempted cases here. Different environment. Exclude both interrupted index-32 operations throughout.",
    }


if __name__ == "__main__":
    with patch.multiple(
        study, ROOT=ROOT, PLAN=PLAN, population=remaining, receipt=receipt
    ):
        if sys.argv[1:] == ["--pin"]:
            with PLAN.open("x") as f:
                print(json.dumps(receipt(), indent=2, sort_keys=True), file=f)
        elif sys.argv[1:] == ["--run"]:
            asyncio.run(study.run())
        elif not sys.argv[1:]:
            print(json.dumps(study.report(), indent=2, sort_keys=True))
        else:
            raise SystemExit(2)
