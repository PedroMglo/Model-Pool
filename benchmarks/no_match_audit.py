"""Independently match replay hashes to old detections, including every refusal."""

import json
import math
from collections import Counter
from pathlib import Path
from statistics import median

import no_match_trial as trial
from check import HERE, digest, require

from model_pool_mcp.qualification import seal

REPORT = HERE / "results/no-match.json"


def audit():
    report = json.loads(REPORT.read_text())
    plan = json.loads(trial.PLAN.read_text())
    stamp = json.loads((trial.FOLDER / "seal").read_text())
    require(
        plan == report["receipt"]
        and digest(trial.FOLDER / "seal") == report["sealed"]
        and stamp["plan"] == digest(trial.PLAN)
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and all(digest(HERE / "results" / k) == v for k, v in plan["baseline"].items()),
        "Frozen reports",
    )
    old = trial.previous.WORK
    original = json.loads((old / "seal").read_text())
    previous = json.loads((HERE / "results/open-boxes.json").read_text())
    statuses = json.loads((HERE / "results/open-box-parity.json").read_text())
    require(
        digest(old / "seal") == statuses["sealed"] == previous["sealed"], "Reference"
    )
    require(
        original["hashes"].keys()
        == stamp["hashes"].keys()
        == {str(i) for i in range(plan["cases"])},
        "Coverage",
    )
    refused = []
    controls = Counter()
    times = []
    boxes = 0
    peak = 0
    for i in range(plan["cases"]):
        a, b = [folder / f"{i}.json" for folder in (old, trial.FOLDER)]
        require(
            digest(a) == original["hashes"][str(i)]
            and digest(b) == stamp["hashes"][str(i)],
            "Observation hash",
        )
        before, after = [json.loads(p.read_text()) for p in (a, b)]
        expected = before["objects"]
        require(
            seal(expected) == after["answer"] and after["matches"] == len(expected),
            "Changed boxes",
        )
        require(
            0 < after["seconds"] <= plan["policy"][trial.BOX]["max_seconds"]
            and after["seconds"] <= after["case_seconds"] <= plan["case_seconds"]
            and 0 < after["peak"] <= plan["policy"][trial.BOX]["max_mib"] * 1024,
            "Cost ceiling",
        )
        if expected:
            require(before["status"] == after["status"] == "ok", "Lost detection")
        else:
            require(
                before["status"] == "error"
                and before["error"] == "empty_result"
                and after["status"] == "abstain",
                "Unexpected outcome",
            )
            refused.append(i)
        require(after["control"] == (not expected or i % 64 == 0), "Control sample")
        if after["control"]:
            controls[after["status"]] += 1
        times.append(after["seconds"])
        peak = max(peak, after["peak"])
        boxes += len(expected)
    times.sort()
    require(
        seal(refused) == statuses["partition"]
        and len(refused) == statuses["empty"] == report["statuses"]["abstain"]
        and boxes == previous["predictions"] == report["boxes"]
        and controls == report["controls"]
        and report["entity"] == stamp["entity"]
        and stamp["entity"]["answer"] == seal([]),
        "Denominator",
    )
    cost = report["cost"]
    require(
        peak == cost["peak"]
        and median(times) == cost["p50"]
        and times[math.ceil(0.95 * len(times)) - 1] == cost["p95"]
        and max(times) == cost["max"]
        and math.isclose(math.fsum(times), cost["seconds"]),
        "Cost summary",
    )
    return {
        "script": digest(Path(__file__)),
        "study": digest(REPORT),
        "matched": len(times),
        "boxes": boxes,
        "empty": len(refused),
        "control": controls,
        "old_code": statuses["code"],
        "corrected_envelopes": len(refused),
        "scope": "No new accuracy claim. Recount against the same population using per-response hashes. Selection and invocation are checked live by the trial.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
