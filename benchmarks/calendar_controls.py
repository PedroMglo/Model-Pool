"""Retrospective additional baselines on the last semester of M4 training only."""

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean

import calendar_audit as audit
from check import HERE, digest, require
from m4_seasonal import naive2
from paired import paired

from model_pool_mcp.statistics import forecast

s = audit.s


def controls(job):
    name, p, context, actual, record = job
    cfg = {"values": context, "horizon": p // 2, "period": p}
    arms = {
        mode: forecast({**cfg, "forecast_mode": mode})["forecast"]
        for mode in ("rolling", "phase")
    }
    arms["naive2"] = naive2(context, p, p // 2)
    return name, {
        "single": record[1],
        "pair": record[2],
        **{mode: s.loss(actual, path, True) for mode, path in arms.items()},
    }


def advantage(job):
    name, mode, pairs = job
    return (
        name,
        mode,
        {
            "smape": fmean(y for _, y in pairs),
            "pair_savings": paired([(i, x, y) for i, (x, y) in enumerate(pairs)]),
        },
    )


def score():
    data = s.replay.read(audit.RESULT)
    proof = s.replay.read(HERE / "results/calendar-audit.json")
    require(
        proof["study"] == digest(audit.RESULT)
        and proof["engine"] == s.climate_trial.base.fingerprint()
        and s.pin() == s.replay.read(s.PLAN),
        "Study",
    )
    with ProcessPoolExecutor(4) as pool:
        groups = {k: [] for k in s.PERIODS}
        for name, loss in pool.map(
            controls,
            (x for x in audit.jobs(data["receipt"]) if x[0] in s.PERIODS),
            chunksize=100,
        ):
            groups[name].append(loss)
        jobs = []
        for name, rows in groups.items():
            prior = data["cohorts"][name]
            require(
                len(rows) == prior["series"]
                and fmean(r["pair"] for r in rows) == prior["error"]["pair"],
                "Series",
            )
            for key in ("single", "rolling", "phase", "naive2"):
                jobs.append((name, key, [(r["pair"], r[key]) for r in rows]))
        results = {k: {} for k in groups}
        for name, mode, row in pool.map(advantage, jobs):
            results[name][mode] = row
    return {
        "script": digest(Path(__file__)),
        "study": digest(audit.RESULT),
        "helpers": {
            p: digest(HERE / p)
            for p in ("calendar_audit.py", "m4_seasonal.py", "paired.py")
        },
        "results": results,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
