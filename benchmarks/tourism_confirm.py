"""Repeat the pinned two-year trial on the untouched complement of its pilot."""

import json
import sys
from pathlib import Path
from unittest.mock import patch

import tourism_long as trial
import tourism_long_audit as review
import tourism_long_score as scorer
from check import HERE, digest, require

PLAN = HERE / "tourism-confirm-plan.json"
ROOT = trial.ROOT.parent / "tourism-confirm"
REPORT = HERE / "results/tourism-confirm.json"
PILOT = trial.PLAN
pilot_plan = trial.pin


def plan():
    prior = pilot_plan()
    require(prior == json.loads(PILOT.read_bytes()), "Pilot changed")
    inventory = json.loads(trial.old.PLAN.read_bytes())["inventory"]
    remaining = {}
    for freq, keys in prior["subset"].items():
        ids = inventory[freq]["included"]
        require(ids[: len(keys)] == keys and len(ids) == len(set(ids)), "Pilot overlap")
        remaining[freq] = ids[len(keys) :]
    require(
        {k: len(v) for k, v in remaining.items()} == {"monthly": 280, "quarterly": 330},
        "Population",
    )
    return {
        **prior,
        "subset": remaining,
        "sample": "All 610 eligible series after excluding the two-year pilot. Same first six months as the short-horizon study. Same origin families, not independent evidence for promotion.",
        "reference": digest(PILOT),
        "pilot_report": digest(HERE / "results/tourism-long.json"),
        "helpers": {
            **prior["helpers"],
            "tourism_confirm.py": digest(Path(__file__)),
            "tourism_long_audit.py": digest(HERE / "tourism_long_audit.py"),
            "tourism_score.py": digest(HERE / "tourism_score.py"),
        },
    }


def main(action):
    with patch.multiple(
        trial, ROOT=ROOT, PLAN=PLAN, DONE=ROOT / "sealed.json", pin=plan
    ):
        if action in ("pin", "run"):
            trial.main(action)
            return
        if action == "score":
            result = scorer.score()
        elif action == "audit":
            with patch.object(review, "REPORT", REPORT):
                result = review.audit()
        else:
            raise ValueError("Expected pin, run, score or audit")
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main(sys.argv[1])
