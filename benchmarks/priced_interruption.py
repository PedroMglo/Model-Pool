"""Preserve all completed blocks of the interrupted study without imputing a result."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import audited_score as score
import priced_validation as validation
from check import digest, require
from squad_context import read

from model_pool_mcp.qualification import seal


def report():
    old = validation.old
    t = validation.trial
    receipt = read(validation.INTERRUPTED)
    pin = read(old.PLAN)
    require(
        receipt["plan"] == digest(old.PLAN)
        and all(digest(old.ROOT / k) == v for k, v in receipt["files"].items()),
        "Interrupted evidence",
    )
    spec, _, cases = old.inventory()
    require(pin["sources"] == spec and seal(cases) == pin["partition"], "Inventory")
    totals = Counter()
    observations = defaultdict(lambda: defaultdict(list))
    blocks = Counter()
    missing = []
    for i, case in enumerate(cases):
        app, block, view, a, b = case
        file = old.WORK / f"{i}.json"
        if not file.exists():
            missing.append({"app": app, "block": block, "view": view, "index": i})
            continue
        row = read(file)
        log = old.WORK / f"{i}.events"
        err = old.WORK / f"{i}.stderr"
        require(
            receipt["files"][str(file.relative_to(old.ROOT))] == digest(file)
            and row["case"] == seal(case)
            and 0 < row["seconds"] <= pin["case_seconds"]
            and row["events"] == digest(log)
            and row["stderr"] == digest(err)
            and row["protocol"] == t.VERSION
            and set(row["outputs"]) == set(t.ARMS) | {"lexical"},
            "Case",
        )
        counts = Counter()
        blocks[app, view] += 1
        for arm, item in row["outputs"].items():
            actions = score.score.actions(a, b, item["links"])
            observations[app, view][arm].extend(actions)
            if arm != "lexical":
                require(
                    bool(item["links"]) != bool(item.get("abstention")),
                    "Empty response",
                )
                counts.update(score.audit_call(arm, block, item))
        observed = t.events(
            log, 1, counts["parity"] // 2, counts["loads"] + counts["parity_loads"]
        )
        require(row["observed"] == observed, "Observer mismatch")
        totals.update(counts)
    require(
        len(missing) == 1
        and missing[0]["index"] == receipt["missing_block"] == 9
        and sum(blocks.values()) == receipt["complete_blocks"] == 11
        and totals["ask"] == 99,
        "Partial study",
    )
    results = {}
    for (app, view), arms in observations.items():
        results.setdefault(app, {})[view] = {
            "blocks": blocks[app, view],
            "methods": {k: score.baseline.assess(v) for k, v in arms.items()},
        }
    return {
        "script": digest(Path(__file__)),
        "receipt": digest(validation.INTERRUPTED),
        "scorer": digest(Path(score.__file__)),
        "observed_complete_blocks": totals,
        "missing": missing,
        "results": results,
        "promotion": False,
        "primary": None,
        "scope": "11 of 12 blocks preserved. A further seven completed methods in block 9 lacked a saved block. No replacement, no pooled claim, no qualification records. The separate diagnostic is excluded.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
