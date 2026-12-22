"""Retrospective decision study on two sealed six-hour forecast experiments."""

import json
from collections import Counter
from pathlib import Path

import appliances
import household
from check import HERE, LOCK, digest, require, verify

COSTS = (1, 5, 20)
DAYS = 28
WINDOWS = 4 * DAYS
MINIMUM = 4
POLICIES = (
    "never",
    "always",
    "point",
    "band",
    "observed",
    "phase_rate",
    "residual",
    "phase_residual",
    "neighbors",
)


def votes(history, offset, point, limit, band):
    """Past outcomes only. Each entry is (start slot, forecast peak, realised peak)."""
    require(
        all(t < offset for t, _, _ in history), "Future or overlapping observations"
    )
    recent = [row for row in history if row[0] >= offset - WINDOWS]
    phase = [row for row in recent if (offset - row[0]) % 4 == 0]
    neighbors = sorted(recent, key=lambda r: (abs(r[1] - point), -r[0]))[:DAYS]

    def probability(sample, residual=False):
        if len(sample) < MINIMUM:
            return (int(point > limit), 1)
        events = sum(
            (actual - pred > limit - point if residual else actual > limit)
            for _, pred, actual in sample
        )
        return int(events), len(sample)

    return {
        "never": (0, 1),
        "always": (1, 1),
        "point": (int(point > limit), 1),
        "band": (int(band > limit), 1),
        "observed": probability(recent),
        "phase_rate": probability(phase),
        "residual": probability(recent, True),
        "phase_residual": probability(phase, True),
        "neighbors": probability(neighbors),
    }


def decision(pair, price):
    events, total = pair
    require(0 <= events <= total and total > 0 and price > 0, "Invalid counts")
    return events * price > total - events


def replay(cases):
    stats = {
        str(c): {k: Counter(tp=0, fp=0, fn=0, tn=0) for k in POLICIES} for c in COSTS
    }
    warm = Counter()
    history = []
    previous = None
    for offset, point, limit, band, outcome in cases:
        require(previous is None or offset > previous, "Time order")
        previous = offset
        history = [row for row in history if row[0] >= offset - WINDOWS]
        estimates = votes(history, offset, point, limit, band)
        for k in POLICIES[4:]:
            warm[k] += estimates[k][1] == 1
        for c in COSTS:
            for k, estimate in estimates.items():
                flag = decision(estimate, c)
                label = (
                    ("tp" if flag else "fn")
                    if outcome > limit
                    else ("fp" if flag else "tn")
                )
                stats[str(c)][k][label] += 1
        history.append((offset, point, outcome))
    for c, arms in stats.items():
        for row in arms.values():
            row["cost"] = row["fp"] + int(c) * row["fn"]
    return {"fallbacks": dict(warm), "costs": stats}


def stream(adapter, grid, starts, horizon, cap, hashes):
    for start in starts:
        file = adapter.WORK / f"{start}.json"
        require(digest(file) == hashes[file.name], "Changed predictions")
        row = json.loads(file.read_text())["rows"]["phase_peak"]
        point = max(row["point"])
        require(
            row["alarm"] == (point > cap)
            and len(row["point"]) == len(row["band"]) == horizon,
            "Prediction scope",
        )
        upper = max(x[1] for x in row["band"])
        yield (
            start // horizon,
            point,
            cap,
            upper,
            float(grid[start : start + horizon].max()),
        )


def report():
    verify()
    results = {}
    refs = {}
    for name, adapter in (("appliances", appliances), ("household", household)):
        path = HERE / f"results/q01-{name}.json"
        refs[path.name] = digest(path)
        doc = json.loads(path.read_text())
        sealed = adapter.WORK / "sealed.json"
        require(
            doc["sealed"] == digest(sealed)
            and doc["receipt"]["lock"] == LOCK
            and digest(Path(adapter.__file__)) == doc["receipt"]["adapter"]
            and digest(adapter.SOURCE) == adapter.SHA,
            "Inventory",
        )
        hashes = json.loads(sealed.read_text())["hashes"]
        grid, info = adapter.load()
        groups = {}
        if adapter is appliances:
            groups[name] = (info, adapter.CASES, 12, doc["pooled"])
        else:
            for y in adapter.YEARS:
                spec, cap, starts = adapter.partition(grid, y)
                require(spec == doc["receipt"]["years"][str(y)], "Years")
                groups[str(y)] = (cap, starts, 24, doc["years"][str(y)])
        require(
            len(hashes) == sum(len(group[1]) for group in groups.values()), "Population"
        )
        data = {}
        pooled = {str(w): {k: Counter() for k in POLICIES} for w in COSTS}
        for label, (cap, starts, horizon, original) in groups.items():
            runs = replay(stream(adapter, grid, starts, horizon, cap, hashes))
            for w, arms in runs["costs"].items():
                for method, row in arms.items():
                    require(
                        row["tp"] + row["fn"] == original["excess"]
                        and row["tn"] + row["fp"] == original["n"] - original["excess"],
                        "Scope",
                    )
                    if method in ("point", "band"):
                        require(
                            row["cost"]
                            == original["methods"]["phase_peak"][method]["cost"][w],
                            "Original cost",
                        )
                    pooled[w][method].update(row)
            data[label] = runs
        results[name] = {"groups": data, "pooled": pooled, "n": len(hashes)}
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "sources": refs,
        "scope": "Development replay of existing MCP point and upper-band forecasts. No new forecasts, no promotion. Alert when past event count times miss cost strictly exceeds non-event count. Reset at each source and calendar year for Household. Six-hour non-overlapping slots. Use up to 28 past days, skipping unavailable slots, with point fallback below four examples. Phase uses the same daily slot. Neighbors use up to 28 closest predicted peaks, breaking ties by recency. Residual adds past peak errors to the current peak. Never uses current or future outcomes for the decision.",
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
