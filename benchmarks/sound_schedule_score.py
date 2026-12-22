"""Independent MP3 header check and exhaustive scheduling oracle."""

import itertools
import json
import math
import subprocess
import sys
from collections import Counter
from fractions import Fraction

import sound_schedule as study
from check import digest, require
from horizon_trial import save
from squad_context import read


def reference(paths):
    script = """
import sys,json
from mutagen.mp3 import MP3
rows=[]
for path in json.load(sys.stdin):
    info=MP3(path).info
    rows.append([info.sample_rate,info.channels,info.length])
print(json.dumps(rows,allow_nan=False))
"""
    return json.loads(
        subprocess.check_output(
            ["/usr/bin/python3", "-I", "-B", "-c", script],
            input=json.dumps([str(p) for p in paths]),
            text=True,
            timeout=20,
        )
    )


def audit(job, weights, values, percent, slots):
    cap = sum(weights) * percent // 100
    require(job["capacity"] == cap, "Total")
    indices = range(len(values))

    def utility(subset):
        return sum(values[i] for i in subset)

    def cost(subset):
        return sum(weights[i] for i in subset)

    optimum = max(
        utility(subset)
        for size in range(slots + 1)
        for subset in itertools.combinations(indices, size)
        if cost(subset) <= cap
    )
    if optimum:
        chosen = job["selected"]
        require(
            job["status"] == "ok"
            and 0 < len(chosen) <= slots
            and len(set(chosen)) == len(chosen)
            and all(type(i) is int and i in indices for i in chosen)
            and cost(chosen) == job["used"] <= cap
            and utility(chosen) == job["total_value"] == optimum,
            "Selection",
        )
    else:
        require(
            job == {"status": "abstain", "reason": "no_clip_fits", "capacity": cap},
            "Empty",
        )
    controls = {}
    for name, key in (
        ("priority", lambda i: -values[i]),
        ("density", lambda i: -Fraction(values[i], weights[i])),
    ):
        chosen = []
        for i in sorted(indices, key=key):
            if len(chosen) < slots and cost(chosen) + weights[i] <= cap:
                chosen.append(i)
        controls[name] = utility(chosen)
    return optimum, controls


def score():
    pin = read(study.PLAN)
    root = study.ROOT
    require(
        study.plan() == pin
        and read(root / "predictions.seal")
        == {
            "predictions": digest(root / "predictions.json"),
            "events": digest(root / "events"),
        },
        "Provenance",
    )
    data = read(root / "predictions.json")
    require(
        data["plan"] == digest(study.PLAN)
        and set(data["groups"]) == set(pin["groups"])
        and 0 < data["seconds"] <= pin["seconds"],
        "Trials",
    )
    batches = study.inventory()
    seen = set()
    scores = {}
    for name, group in data["groups"].items():
        paths = batches[name]
        expected = reference(paths)
        weights = []
        hits = 0
        differences = []
        for clip, (hz, channels, seconds) in zip(group["clips"], expected, strict=True):
            require(
                0 < seconds
                and clip["ticks"] == math.ceil(clip["seconds"] * 10) + pin["padding"],
                "Duration",
            )
            weights.append(clip["ticks"])
            diff = abs(seconds - clip["seconds"])
            differences.append(diff)
            hits += (
                clip["codec"] == "mp3"
                and clip["rate"] == hz
                and clip["channels"] == channels
                and diff <= 0.1
            )
        expected_ops = ["media_info"] * len(paths) + [
            "stats",
            "optimize_selection",
        ] * len(pin["scenarios"])
        for row, op in zip(group["trace"], expected_ops, strict=True):
            ids = row["evidence"]
            require(
                row["operation"] == op
                and row["request"] not in seen
                and len(set(ids)) == len(ids) == (1 if op == "media_info" else 2)
                and all(ids),
                "Trace",
            )
            seen.add(row["request"])
        values = pin["groups"][name]["priorities"]
        cases = []
        for job, (percent, slots) in zip(group["jobs"], pin["scenarios"], strict=True):
            best, controls = audit(job, weights, values, percent, slots)
            used = sum(expected[i][2] for i in job.get("selected", []))
            cases.append(
                {
                    "percent": percent,
                    "slots": slots,
                    "points": best,
                    "controls": controls,
                    "selected": len(job.get("selected", [])),
                    "capacity": job["capacity"],
                    "fits_reference": used * 10 <= job["capacity"],
                }
            )
        scores[name] = {
            "headers": hits,
            "n": len(paths),
            "max_difference_ms": max(differences) * 1000,
            "cases": cases,
        }
    require(len(seen) == 94, "Trace count")
    rows = [row for group in scores.values() for row in group["cases"]]
    timing = sorted(data["times"])
    events = Counter((root / "events").read_text().splitlines())
    require(
        events == data["events"]
        and len(timing) == 188
        and 0 < timing[0] <= timing[-1] <= 30,
        "Call audit",
    )
    return {
        "plan": digest(study.PLAN),
        "predictions": digest(root / "predictions.json"),
        "events": events,
        "seconds": data["seconds"],
        "calls": len(timing),
        "p50": timing[93],
        "p95": timing[178],
        "groups": scores,
        "headers": sum(g["headers"] for g in scores.values()),
        "schedules": len(rows),
        "nonempty": sum(bool(r["selected"]) for r in rows),
        "fits_reference": sum(r["fits_reference"] for r in rows if r["selected"]),
        "points": sum(r["points"] for r in rows),
        "controls": {
            name: {
                "points": sum(r["controls"][name] for r in rows),
                "improved": sum(r["controls"][name] < r["points"] for r in rows),
            }
            for name in ("priority", "density")
        },
        "scope": "Local supplemental diagnostic with real headers and simulated priorities. Manual consumer composition on fixed measurements. Control utility excludes measurement and solver latency. No model or team promotion.",
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["score"]:
        save(study.REPORT, score())
    elif sys.argv[1:] == ["check"]:
        require(score() == read(study.REPORT), "Report drift")
    else:
        raise SystemExit("Expected score or check")
