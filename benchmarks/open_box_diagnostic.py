"""Report localization after a strict cross-interface failure, keeping the veto."""

import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

import open_box_score as frozen
from check import digest, require

trial = frozen.trial


def diagnostic():
    try:
        frozen.score()
    except ValueError as exc:
        require(str(exc) == "Trace and parity", "Unexpected failure")
    else:
        raise ValueError("No outstanding discrepancy")
    seal = json.loads((trial.WORK / "seal").read_text())
    old = json.loads((trial.trial.WORK / "seal").read_text())
    pin = json.loads(trial.PLAN.read_text())
    rows = {}
    changed = 0
    controls = []
    for i, (key, _) in enumerate(trial.trial.population()):
        path = trial.WORK / f"{i}.json"
        prior = trial.trial.WORK / path.name
        require(
            digest(path) == seal["hashes"][str(i)]
            and digest(prior) == old["hashes"][str(i)],
            "Predictions",
        )
        r = json.loads(path.read_text())
        require(
            0 < r["seconds"] <= pin["policy"]["max_seconds"]
            and r["case_seconds"] + seal["setup"] < pin["case_seconds"]
            and r["traced"] == bool(r["objects"]),
            "Trace and time",
        )
        if i % 64 == 0:
            require(
                set(r["parity"]) == {"cli", "pt", "en"}
                and all(type(v) is bool for v in r["parity"].values()),
                "Missing control",
            )
            controls.append(r["parity"])
            if not all(r["parity"].values()):
                require(
                    r["error"] == "empty_result"
                    and not r["objects"]
                    and r["parity"]["cli"],
                    "Different discrepancy",
                )
        else:
            require(not r["parity"], "Unexpected control")
        known = json.loads(prior.read_text())["detect_objects"]["observed"]
        changed += set(known.get("labels", [])) != {b["label"] for b in r["objects"]}
        rows[key] = r
    require(len(rows) == len(seal["hashes"]) == trial.source.SIZE, "Complete")
    boxes, negative, total = frozen.references(set(rows), pin)
    times = sorted(r["seconds"] for r in rows.values())
    return {
        "receipt": pin,
        "diagnostic": digest(Path(__file__)),
        "failed_gate": "Trace and parity",
        "sealed": digest(trial.WORK / "seal"),
        "cases": len(rows),
        "traced_successes": sum(r["traced"] for r in rows.values()),
        "errors": Counter(r["error"] for r in rows.values() if r["error"]),
        "loads_unknown": sum(r["loads"] is None for r in rows.values()),
        "controls": len(controls),
        "strict_matches": {
            lang: sum(c[lang] for c in controls) for lang in controls[0]
        },
        "changed_labels": changed,
        "boxes_all_categories": total,
        "predictions": sum(len(r["objects"]) for r in rows.values()),
        "resources": {
            "seconds": sum(times),
            "p50": median(times),
            "p95": times[math.ceil(0.95 * len(times)) - 1],
            "max": max(times),
            "peak": max(r["peak"] or 0 for r in rows.values()),
        },
        "all": frozen.summarize(rows, boxes, negative, False),
        "without_groups": frozen.summarize(rows, boxes, negative, True),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(diagnostic(), indent=2, sort_keys=True, allow_nan=False))
