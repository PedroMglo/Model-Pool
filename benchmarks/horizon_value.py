"""Post-hoc phase attribution. Keep these diagnostics outside promotion evidence."""

import json
from collections import Counter
from pathlib import Path
from statistics import fmean

import horizon_long
import horizon_score
import horizon_trial as trial
from check import HERE, digest, require
from paired import paired

from model_pool_mcp.seasonal import MEMBERS
from model_pool_mcp.statistics import forecast


def replay(values, record):
    inputs = {"forecast_mode": "phase", "horizon": 3, "period": 12, "values": values}
    result = forecast(inputs, research=True)
    require(
        result["forecast"] == record["point"]
        and result["method"] == record["method"]
        and result["empirical_band"] == record["band"],
        "Sealed phase forecast",
    )
    single = min(MEMBERS, key=result["validation_mae"].get)
    paths = {
        **result["candidates"],
        "best_on_history": result["candidates"][single],
        "phase": result["forecast"],
        **{
            "without_" + name: forecast(inputs, omit=(name,))["forecast"]
            for name in MEMBERS
        },
    }
    combined = len(result["weights"]) > 1
    require(
        combined or paths["phase"] == paths["best_on_history"], "Individual fallback"
    )
    return single, combined, paths


def evaluate(seq, rows, size):
    records = []
    for t, row in zip(horizon_long.TIMES, rows, strict=True):
        require(t == row["t"], "Origin")
        arm = row["results"]["phase"]
        single, combined, paths = replay(seq[t - size : t], arm)
        actual = seq[t : t + 3]
        losses = {
            k: fmean(abs(a - b) for a, b in zip(actual, v, strict=True))
            for k, v in paths.items()
        }
        records.append((2000 + t // 12, single, combined, losses))
    return {
        "blend": sum(blended for _, _, blended, _ in records),
        "individual_choices": dict(Counter(single for _, single, _, _ in records)),
        "mae": {k: fmean(loss[k] for _, _, _, loss in records) for k in records[0][-1]},
        "mae_saved_by_phase": {
            k: paired([(year, loss["phase"], loss[k]) for year, _, _, loss in records])
            for k in records[0][-1]
            if k != "phase"
        },
    }


def audit():
    grid, pin = horizon_long.pin()
    require(pin == json.loads(horizon_long.PLAN.read_text()), "Control plan")
    base = horizon_score.score()
    controls = horizon_long.score(grid)
    require(
        base == json.loads(horizon_score.RESULT.read_text())
        and controls == json.loads((HERE / "results/horizon-long.json").read_text()),
        "Aggregate",
    )
    extra = json.loads(horizon_long.FILE.read_text())
    out = {}
    for name, seq in grid.items():
        short = json.loads((trial.ROOT / f"{name}-predictions.json").read_text())[24:]
        out[name] = {}
        for size, rows, arm in [
            (72, short, base["results"][name]["methods"]["phase"]),
            (144, extra[name], controls["results"][name]["phase"]),
        ]:
            group = evaluate(seq, rows, size)
            require(group["mae"]["phase"] == arm["mae"], "Mean")
            out[name][str(size)] = group
    return {
        "adapter": digest(Path(__file__)),
        "plan": digest(trial.PLAN),
        "control": digest(horizon_long.PLAN),
        "scope": "Retrospective component diagnostics on the same 56 quarters. Omit one rule at a time and recompute selection. No new evidence units or timing estimates.",
        "results": out,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2, allow_nan=False))
