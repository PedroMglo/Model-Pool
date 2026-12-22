"""Retrospective alert tradeoffs. Read aggregates only, with no parameter fitting."""

import json
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

from check import HERE, LOCK, digest, require
from tsb_coverage import MANIFESTS, coverage

BASE = HERE / "results"


def frontier(methods):
    """For each affine loss, intersect its closed half-lines against every peer."""
    result = {}
    for name, (false, missed) in methods.items():
        low, high = Fraction(0), None
        for other_false, other_missed in methods.values():
            slope = missed - other_missed
            gap = other_false - false
            if slope == 0:
                if gap < 0:
                    break
            elif slope > 0:
                limit = Fraction(gap, slope)
                high = min(high, limit) if high is not None else limit
            else:
                low = max(low, Fraction(gap, slope))
        else:
            if high is None or high >= low:
                result[name] = [str(low), str(high) if high is not None else None]
    require(result, "Missing lower envelope")
    return result


def summarize(rows):
    methods = {}
    events = None
    for name in rows[0]:
        require(all(r.keys() == rows[0].keys() for r in rows), "Different arms")
        for r in rows:
            item = r[name]
            require(
                0 <= item["detected"] <= item["events"]
                and 0 <= item["matched"] <= item["alerts"]
                and len({arm["events"] for arm in r.values()}) == 1,
                "Invalid population",
            )
        events = sum(r[name]["events"] for r in rows)
        methods[name] = [
            sum(r[name]["alerts"] - r[name]["matched"] for r in rows),
            events - sum(r[name]["detected"] for r in rows),
        ]
    methods["silent"] = [0, events]
    return {
        "series": len(rows),
        "events": events,
        "loss_terms": methods,
        "optimal_intervals": frontier(methods),
    }


def report():
    inventory = BASE / "q03-coverage.json"
    pin = json.loads(inventory.read_text())
    require(pin == coverage(), "Reconcile source inventory first")
    groups = defaultdict(list)
    for trial in MANIFESTS:
        path = BASE / f"q03-{trial}.json"
        require(pin["hashes"][path.name] == digest(path), "Digest")
        for row in json.loads(path.read_text())["series"].values():
            if trial == "mgab":
                origin, kind = "MGAB", "U"
                scores = {k: row[k] for k in ("isolation_forest", "robust")}
            else:
                origin, kind = row["source"], row.get("kind", "U")
                scores = row["metrics"]
            split = row["split"]
            if origin == "NAB":
                split = "replay-" + split
            groups[f"{origin}/{kind}/{split}"].append(scores)
    require(sum(map(len, groups.values())) == pin["totals"]["scored"], "Coverage")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "inventory": digest(inventory),
        "scope": "Post hoc Q03 diagnostic. Keep sources, development, evaluation, replications and channel types separate. Interrupted series excluded. No recalibration. Silent is an algebraic no-alert reference. No use for decisions.",
        "loss": "Unmatched alert intervals plus w times missed events for w >= 0. No charge for repeated matched intervals, duration or delay. Optimal intervals are closed with rational endpoints. Null right end means infinity. Ties retained.",
        "groups": {k: summarize(v) for k, v in sorted(groups.items())},
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
