"""Resume sealed scoring when a single batch has no warm latency."""

import json
from pathlib import Path
from unittest.mock import patch

import intent_examples as trial
from check import digest, require
from massive_score import costs


def batch_costs(calls):
    if len(calls) != 1:
        return costs(calls)
    row = calls[0]
    return {
        "calls": 1,
        "seconds": row["seconds"],
        "first": row["seconds"],
        "p50": row["seconds"],
        "p95": row["seconds"],
        "steady_p50": None,
        "peak": row["peak"],
        "traced": int(row["traced"]),
        "selected": int(row["selected"]),
        "loads": row["loads"],
        "failures": int(row["status"] != "ok"),
    }


def resume():
    pin = trial.freeze()
    require(pin == json.loads(trial.PLAN.read_text()), "Plan")
    for lang in trial.m.LOCALES:
        seal = json.loads((trial.ROOT / lang / "seal").read_text())
        require(seal["plan"] == digest(trial.PLAN), "Missing paired trial")
    with patch.object(trial, "costs", batch_costs):
        results = {lang: trial.score(lang, pin) for lang in trial.m.LOCALES}
    return {"receipt": pin, "scorer": digest(Path(__file__)), "results": results}


if __name__ == "__main__":
    print(json.dumps(resume(), indent=2, allow_nan=False))
