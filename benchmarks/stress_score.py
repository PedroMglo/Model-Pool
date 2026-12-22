"""Score original sealed predictions, accepting explicit null optional CLI ceilings."""

import json
import math
import sys
from pathlib import Path

import fitcost
import stress_choice as study
from check import digest, require

from model_pool_mcp.qualification import read_record, seal


def limits(label, metric, raw):
    fixed = {
        "max_p95_ms": None,
        "max_peak_mib": None,
        **study.PROFILES[label],
        "score_limit": fitcost.SCORES[metric],
    }
    require(raw == fixed, "Limits")
    return {k: v for k, v in raw.items() if v is not None}


def score(wheel):
    plan = study.pin(wheel)
    saved = study.ROOT / "predictions.json"
    require(
        plan == fitcost.read(study.PLAN)
        and fitcost.read(study.ROOT / "seal")
        == {"plan": digest(study.PLAN), "predictions": digest(saved)},
        "Receipt",
    )
    old = fitcost.read(study.INDEX)["results"]
    results = {k: [] for k in study.PROFILES}
    for campaign, origin, label, out in fitcost.read(saved):
        apps = plan["records"][campaign]
        metric = "link_f1" if campaign == "assignment" else "loss_per_source_10"
        constraints = limits(label, metric, out["limits"])
        (prior,) = [x for x in old[label]["cases"] if x["origin"] == origin]
        require(
            out["evaluation_choice"] == prior["choice"]
            and out["origins"] == sorted(set(apps) - {origin})
            and out["metric"] == metric
            and out["promotion"] is False,
            "Historical choice",
        )
        acceptable = []
        require(set(out["options"]) == set(apps[origin]), "Controls")
        for name, option in out["options"].items():
            peers = {k: apps[k][name] for k in out["origins"]}
            expected = {
                k: bad
                for k, v in peers.items()
                if (bad := study.failures(v, constraints))
            }
            for i, key in enumerate(("total_ms", "stress_total_ms")):
                require(
                    option["stress_records" if i else "records"]
                    == {k: v[i] for k, v in peers.items()},
                    "Evidence",
                )
                require(
                    option[key]
                    == math.fsum(
                        read_record(study.path(v[i])).resources.total_ms
                        for v in peers.values()
                    ),
                    "Timing",
                )
            require(option["rejected"] == expected, "Eligibility")
            if not expected:
                acceptable.append((option["total_ms"], name))
        require(
            out["choice"] == (min(acceptable)[1] if acceptable else None), "Decision"
        )
        issues = {
            name: study.failures(v, constraints) for name, v in apps[origin].items()
        }
        results[label].append(
            {
                "study": campaign,
                "origin": origin,
                "select": prior["choice"],
                "stress": out["choice"],
                "issues": issues,
                "receipt": seal(out),
            }
        )
    return {
        "plan": digest(study.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(study.ROOT / "seal"),
        "summary": {k: study.summary(v) for k, v in results.items()},
        "cases": results,
        "promotion": False,
    }


if __name__ == "__main__":
    print(
        json.dumps(score(Path(sys.argv[1])), sort_keys=True, allow_nan=False, indent=2)
    )
