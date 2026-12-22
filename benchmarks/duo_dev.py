"""Descriptive component replay on the two previously observed monthly series."""

import json
from collections import Counter
from pathlib import Path
from statistics import fmean

import duo_trial
import horizon_score
import horizon_trial
from check import HERE, digest, require
from duo_score import PAIR, SINGLE
from paired import paired

from model_pool_mcp.statistics import forecast


def evaluate(seq):
    rows = []
    for t in range(144, 312, 3):
        data = {"values": seq[t - 144 : t], "horizon": 3, "period": 12}
        paths = {
            mode: forecast(dict(data, forecast_mode=mode)) for mode in duo_trial.MODES
        }
        losses = {
            k: fmean(
                abs(x - y) for x, y in zip(r["forecast"], seq[t : t + 3], strict=True)
            )
            for k, r in paths.items()
        }
        rows.append(
            (2000 + t // 12, losses, "+".join(paths[PAIR]["selection"]["selected"]))
        )
    return {
        "mae": {k: fmean(loss[k] for _, loss, _ in rows) for k in duo_trial.MODES},
        "choices": dict(Counter(choice for _, _, choice in rows)),
        "saved_vs_single": paired([(y, d[PAIR], d[SINGLE]) for y, d, _ in rows]),
    }


def audit():
    _, pin = duo_trial.pin()
    require(pin == json.loads(duo_trial.PLAN.read_text()), "Engine")
    long = HERE / "results/horizon-long.json"
    old = json.loads(horizon_score.RESULT.read_text())
    control = json.loads(long.read_text())
    require(old["receipt"]["plan"] == digest(horizon_trial.PLAN), "Prior plan")
    groups = {}
    for name, spec in old["receipt"]["sources"].items():
        path = horizon_trial.ROOT / (name + ".json")
        require(digest(path) == spec["sha256"], "Series")
        seq = horizon_trial.series(json.loads(path.read_text()), spec["dimensions"])
        case = evaluate(seq)
        for k in ("rolling", "phase"):
            require(case["mae"][k] == control["results"][name][k]["mae"], "Long replay")
        require(
            case["mae"]["prequential"]
            == old["results"][name]["methods"]["prequential"]["mae"],
            "Policy replay",
        )
        groups[name] = case
    return {
        "plan": digest(duo_trial.PLAN),
        "base": digest(horizon_score.RESULT),
        "long": digest(long),
        "adapter": digest(Path(__file__)),
        "results": groups,
        "scope": "Post-hoc component replay on known series. No new MCP requests or independent evidence.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2, allow_nan=False))
