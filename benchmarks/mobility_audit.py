"""Independent counts, lead times and error decomposition from sealed outputs."""

import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from statistics import median
from zipfile import ZipFile

import mobility
from check import HERE, LOCK, digest, require
from mobility_score import load

from model_pool_mcp.qualification import seal

HOUR = "e03de4ee4ef4dc376ac6e04bf829673c6269e8eba5c60fa121640fa2f829504f"


def inventory():
    with ZipFile(mobility.ROOT / "capital.zip") as archive:
        raw = archive.read("hour.csv")
    require(hashlib.sha256(raw).hexdigest() == HOUR, "Capital hours")
    dates = defaultdict(dict)
    for r in csv.DictReader(raw.decode().splitlines()):
        d = r["dteday"]
        h = int(r["hr"])
        require(0 <= h < 24 and h not in dates[d], "Repeated hour")
        dates[d][h] = int(r["cnt"])
    y = [sum(hours.values()) for _, hours in sorted(dates.items())]
    require(y == mobility.series("capital"), "Daily vs hourly counts")
    coverage = Counter(map(len, dates.values()))
    seoul = defaultdict(list)
    for r in mobility.source("seoul"):
        d, m, yr = map(int, r["Date"].split("/"))
        seoul[date(yr, m, d)].append(int(r["Rented Bike Count"]))
    z = [sum(counts) for _, counts in sorted(seoul.items())]
    require(z == mobility.daily("seoul"), "Independent grouping")
    return {"capital": y, "seoul": z}, dict(sorted(coverage.items()))


def audit_city(city, y, group):
    cap = sorted(y[:84], reverse=True)[4]
    require(group["capacity"] == cap, "Initial threshold")
    hits = {k: set() for k in mobility.MODES}
    actual = set()
    errors = {k: defaultdict(list) for k in hits}
    for t in range(84, len(y), 7):
        row = json.loads((mobility.ROOT / city / f"{t}.json").read_text())
        future = y[t : t + 7]
        if any(v > cap for v in future):
            actual.add(t)
        for k, r in row["results"].items():
            if any(v > cap for v in r["point"]):
                hits[k].add(t)
            require((t in hits[k]) == r["alert"], "Threshold")
            for j, (obs, estimate) in enumerate(zip(future, r["point"], strict=True)):
                errors[k][j].append(abs(obs - estimate))
    results = {}
    for arm, alerts in hits.items():
        stats = group["methods"][arm]
        e = errors[arm]
        require(
            len(actual & alerts) == stats["tp"]
            and len(alerts - actual) == stats["fp"]
            and len(actual - alerts) == stats["fn"]
            and math.isclose(
                math.fsum(map(math.fsum, e.values())) / (len(y) - 84),
                stats["mae"],
                rel_tol=1e-12,
            ),
            "Independent forecast check",
        )
        results[arm] = {
            "by_lead": [
                {"days": len(e[j]), "mae": math.fsum(e[j]) / len(e[j])}
                for j in range(7)
            ],
            "unique_true_positives": len(
                (alerts & actual).difference(*(v for k, v in hits.items() if k != arm))
            ),
            "unique_false_positives": len(
                (alerts - actual).difference(*(v for k, v in hits.items() if k != arm))
            ),
        }
    return {
        "events": len(actual),
        "common_misses": len(actual.difference(*hits.values())),
        "common_false_alarms": len(set.intersection(*hits.values()) - actual),
        "methods": results,
    }


def spans(indices):
    result = []
    for i in sorted(indices):
        if not result or i != result[-1][-1] + 1:
            result.append([])
        result[-1].append(i)
    return result


def events(actual, flags):
    delays = []
    for block in spans(actual):
        first = next((i for i in block if i in flags), None)
        if first is not None:
            delays.append(first - block[0])
    triggered = spans(flags)
    return {
        "events": len(spans(actual)),
        "detected": len(delays),
        "alerts": len(triggered),
        "matched": sum(bool(actual.intersection(b)) for b in triggered),
        "first_hit_offset_hours": delays,
    }


def audit_service(group):
    items = mobility.source("seoul")
    actual = {i for i, r in enumerate(items) if r["Functioning Day"] == "No"}
    y = [int(r["Rented Bike Count"]) for r in items]
    data = json.loads((mobility.ROOT / "closures/0.json").read_text())["results"]
    masks = {
        k: {i for i, v in enumerate(r["scores"]) if v > 0} for k, r in data.items()
    }
    masks["agreement"] = masks["temporal"] & masks["retrospective"]
    masks["zero"] = {i for i, v in enumerate(y) if v == 0}
    masks["robust"] = set()
    for start in range(0, len(y), 1024):
        window = y[start : start + 1024]
        center = median(window)
        dev = [abs(v - center) for v in window]
        threshold = 3 * 1.4826 * median(dev)
        masks["robust"].update(start + j for j, d in enumerate(dev) if d > threshold)
    summary = {}
    for arm, flags in masks.items():
        counts = events(actual, flags)
        r = group["methods"][arm]
        require(
            all(r[k] == counts[k] for k in ("events", "detected", "alerts", "matched"))
            and r["tp"] == len(actual & flags)
            and r["fn"] == len(actual - flags)
            and r["fp"] == len(flags - actual),
            "Independent service check",
        )
        summary[arm] = counts
    return summary


def report():
    path = HERE / "results/mobility.json"
    data = json.loads(path.read_text())
    plan = json.loads(mobility.PLAN.read_text())
    require(
        data["receipt"] == plan
        and plan["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and all(seal(load(k)) == v["evidence"] for k, v in data["results"].items()),
        "Receipt",
    )
    seq, coverage = inventory()
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "source": digest(path),
        "capital_hour_sha256": HOUR,
        "capital_hours_per_day": coverage,
        "cities": {k: audit_city(k, y, data["results"][k]) for k, y in seq.items()},
        "service": audit_service(data["results"]["closures"]),
        "scope": "Post-seal audit. Integer counts and independent grouping. Daily labels validated against available hours. Unique and shared errors across the five direct MCP methods. First matching retrospective flag offsets within closure intervals are not online detection delays.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
