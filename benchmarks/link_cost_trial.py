"""Price wrong UI links on three unseen sources, with paired missing translations."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import assignment_trial as runner
import bitext
import cascade_trial as cascade
import localization as base
from check import HERE, digest, require

from model_pool_mcp.qualification import seal

ROOT = base.ROOT.parent / "link-cost"
PLAN = HERE / "link-cost-plan.json"
WORK = ROOT / "predictions"
NAMES = ["gnome-calculator", "tar", "ark"]
PREVIOUS = (
    (base.PLAN, base.DATA),
    (cascade.PLAN, cascade.ROOT / "inputs"),
    (runner.PLAN, runner.ROOT / "inputs"),
)
PRICES = (10, 1, 5, 20)


def inventory():
    seen = set()
    for path, folder in PREVIOUS:
        previous = json.loads(path.read_text())
        with patch.object(base, "DATA", folder):
            for name, spec in previous["sources"].items():
                require(
                    digest(folder / f"{name}.mo") == spec["dataset"], "Prior catalog"
                )
                for pair in base.extract(name)[0].values():
                    seen.update(s.casefold() for s in pair)
    with patch.multiple(base, DATA=ROOT / "inputs", NAMES=NAMES):
        audit, items = base.inventory()
    for name, rows in items.items():
        keep = {
            key: pair
            for key, pair in rows.items()
            if not any(t.casefold() in seen for t in pair)
        }
        spec = audit[name]
        spec["counts"].update(eligible=len(keep), seen=len(rows) - len(keep))
        require(len(keep) > 1, "Empty application")
        spec["partition"] = seal(list(runner.groups(keep)))
        items[name] = keep
    return audit, items


def freeze():
    pin = cascade.freeze()
    pin["sources"], _ = inventory()
    for p in (Path(__file__), HERE / "assignment_trial.py", *(p for p, _ in PREVIOUS)):
        pin["helpers"][p.name] = digest(p)
    pin["engines"]["assignment"] = pin["engines"]["cascade"]
    pin["configurations"]["assignment"] = cascade.policy("assignment")
    pin["prices"] = list(PRICES)
    pin["method"] += (
        " Include assignment unchanged. Exclude both sides of eligible texts from nine earlier catalogs before scoring."
        " Primary loss per source row is ten times wrong links plus untranslated sources with an available target, divided by eligible sources."
        " A wrong link is charged once even if its correct target was available. No charge for silence on a missing target."
        " Compare with abstain-all. Also report link prices 1, 5 and 20 as sensitivity, no selection on those results."
        " Primary evaluation on complete blocks. Repeat after dropping targets at zero-based indices divisible by five for a paired diagnostic."
        " Report no cost score for a method with failures. Keep all existing precision, coverage, resource and replication gates."
    )
    return pin


def price(row):
    if row["failed_rows"]:
        return None
    deferred = row["targets"] - row["accepted"] + row["false_on_missing"]
    wrong = row["false_links"]
    require(deferred >= 0 and wrong >= 0, "Invalid cost inputs")
    return {str(p): p * wrong + deferred for p in PRICES}


def score():
    report = runner.score()
    start = time.monotonic()
    for track in ("results", "stress"):
        for group in report[track].values():
            methods = group["methods"]
            group["loss"] = {k: price(r) for k, r in methods.items()}
            group["defer_all"] = methods["lexical"]["targets"]
    report["max_case"] += time.monotonic() - start
    require(report["max_case"] < report["receipt"]["case_seconds"], "Cost deadline")
    return report


def main(action):
    # Reuse the frozen trial harness in a dedicated process, without rewriting it.
    with (
        bitext.store(bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
        patch.multiple(
            runner, ROOT=ROOT, PLAN=PLAN, WORK=WORK, inventory=inventory, freeze=freeze
        ),
    ):
        if action in ("plan", "score"):
            print(
                json.dumps(
                    freeze() if action == "plan" else score(), indent=2, allow_nan=False
                )
            )
        elif action == "run":
            asyncio.run(runner.generate(home))
        else:
            raise ValueError("Unexpected action")


if __name__ == "__main__":
    main(sys.argv[1])
