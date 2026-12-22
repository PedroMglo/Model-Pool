"""Descriptive rates by independently registered study, view and method."""

import json
import math
from pathlib import Path

from check import HERE, LOCK, digest, require
from paired import interval

STUDIES = (
    "localization",
    "cascade",
    "assignment",
    "link-cost",
    "adaptive",
    "distractors",
    "overlap",
)
ROOT = HERE / "results"


def ratio(rows):
    n = sum(d for _, _, d in rows)
    hit = sum(k for _, k, _ in rows)
    require(all(0 <= k <= d for _, k, d in rows), "Invalid counts")
    return {
        "numerator": hit,
        "denominator": n,
        "value": hit / n if n else None,
        "interval": interval(rows) if all(d for _, _, d in rows) else None,
    }


def aggregate(groups, arm):
    rows = {name: g["methods"][arm] for name, g in groups.items()}
    prec = ratio([(k, r["correct"], r["accepted"]) for k, r in rows.items()])
    coverage = ratio([(k, r["accepted"], r["eligible"]) for k, r in rows.items()])
    recall = ratio([(k, r["correct"], r["targets"]) for k, r in rows.items()])
    unsupported = ratio(
        [
            (k, r["false_on_missing"], r["eligible"] - r["targets"])
            for k, r in rows.items()
        ]
    )
    below = sorted(
        k
        for k, r in rows.items()
        if r["accepted"] and 100 * r["correct"] < 98 * r["accepted"]
    )
    seconds = math.fsum(r["seconds"] for r in rows.values())
    require(
        all(
            r["precision"] == (r["correct"] / r["accepted"] if r["accepted"] else None)
            and r["coverage"] == r["accepted"] / r["eligible"]
            and r["recall"] == (r["correct"] / r["targets"] if r["targets"] else None)
            and r["correct"] + r["false_links"] == r["accepted"]
            for r in rows.values()
        ),
        "Rate drift",
    )
    return {
        "precision": prec,
        "coverage": coverage,
        "recall": recall,
        "false_rate_on_missing": unsupported,
        "below_precision": below,
        "no_acceptance": sorted(k for k, r in rows.items() if not r["accepted"]),
        "masked_precision_failure": bool(
            prec["value"] is not None and prec["value"] >= 0.98 and below
        ),
        "failures": sum(r["failed_rows"] for r in rows.values()),
        "analysis_seconds": seconds,
        "ms_per_correct": 1000 * seconds / prec["numerator"]
        if prec["numerator"]
        else None,
        "peak_kib": max(
            (r["peak_kib"] for r in rows.values() if r.get("peak_kib")), default=None
        ),
    }


def summarize(study):
    overlap = study == "overlap"
    plan = HERE / ("overlap-restart-plan.json" if overlap else f"{study}-plan.json")
    path = ROOT / f"{study}.json"
    doc = json.loads(path.read_text())
    pin = doc["receipt"]
    require(
        pin == json.loads(plan.read_text()) and pin["protocol"] == LOCK,
        "Study identity",
    )
    spec = pin["sources"]
    result = {
        "plan": digest(plan),
        "source": digest(path),
        "eligibility": ratio(
            [(k, r["counts"]["eligible"], r["universe"]) for k, r in spec.items()]
        ),
    }
    if overlap:
        # Reserved targets are never eligible sources in that view.
        result["eligibility_by_view"] = {
            tag: ratio(
                [
                    (k, s["views"][tag]["sources"], s["universe"])
                    for k, s in spec.items()
                ]
            )
            for tag in ("partial", "disjoint")
        }
        del result["eligibility"]
    for track in ("partial", "disjoint") if overlap else ("results", "stress"):
        if track not in doc:
            require(not overlap, "Missing overlap view")
            continue
        groups = doc[track]
        require(
            groups.keys() == spec.keys()
            and all(
                group["methods"].keys() == {"lexical", *pin["engines"]}
                and all(
                    r["eligible"]
                    == (
                        spec[name]["views"][track]["sources"]
                        if overlap
                        else spec[name]["counts"]["eligible"]
                    )
                    and (
                        not overlap
                        or r["targets"] == spec[name]["views"][track]["available"]
                    )
                    for r in group["methods"].values()
                )
                for name, group in groups.items()
            ),
            "Method or population",
        )
        result[track] = {
            arm: aggregate(groups, arm) for arm in ("lexical", *pin["engines"])
        }
    return result


def report():
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "paired": digest(HERE / "paired.py"),
        "scope": "Descriptive ratios pooled within each study and view. Resample three whole applications 2000 times with the v1 seed. Missing denominator in any application suppresses the interval. Report an origin below 98% even when overall precision meets the target. Failure counts and empty denominators are separate. No pooling across studies, no reclassification or new replications.",
        "studies": {k: summarize(k) for k in STUDIES},
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
