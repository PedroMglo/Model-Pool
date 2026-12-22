"""Cross-country forecast transfer. Reconstruct the frozen and adaptive arms separately."""

import json
import math
import time
from collections import Counter
from statistics import median, fmean

import duo_score as base
import eu26_trial as trial
from check import digest, require
from duo_freeze import compare
from horizon_score import band_score
from paired import interval

PAIR, SINGLE = base.PAIR, base.SINGLE
ONE, TWO = trial.FIXED


def losses(seq, p, t):
    y = seq[t : t + p // 2]
    return {
        k: [abs(a - b) for a, b in zip(v, y, strict=True)]
        for k, v in base.proposals(seq, p, t).items()
    }


def donor(key):
    spec = trial.pt.SOURCES[key]
    file = trial.pt.ROOT / f"{key}.json"
    require(digest(file) == spec["sha256"], "Donor snapshot")
    p, _, series = trial.pt.extract(json.loads(file.read_text()), spec)
    seq = series[spec["primary"]][: 18 * p]
    history = [losses(seq, p, t) for t in range(12 * p, 18 * p, p // 2)]
    scores = {k: fmean(fmean(row[k]) for row in history) for k in history[0]}
    names = [
        min((k for k in scores if ("+" in k) == pair), key=scores.get)
        for pair in (False, True)
    ]
    policy = ONE if scores[names[0]] <= scores[names[1]] else TWO
    require(
        names == trial.SPEC["fixed"][key] and policy == trial.SPEC["donor_policy"][key],
        "Donor choices",
    )
    return scores


def audit_fixed(r, seq, p, j, t, choice):
    require(
        r["parity"] == [True] * (3 if j in (0, 15) else 2)
        and 0 < r["seconds"] <= 60
        and 0 < r["peak"] <= 1024**2
        and r["method"] == ("weighted_ensemble" if "+" in choice else choice)
        and r["selection"]
        == {
            "fixed": True,
            "selected": choice.split("+"),
            "origins": list(range(12 * p, 18 * p, p // 2)),
        }
        and r["point"] == base.proposals(seq, p, t)[choice],
        "Transferred rule",
    )
    previous = [losses(seq, p, i)[choice] for i in range(t - 6 * p, t, p // 2)]
    for x, bounds, errors in zip(
        r["point"], r["band"], zip(*previous, strict=True), strict=True
    ):
        radius = sorted(errors)[10]
        require(bounds == [x - radius, x + radius], "Fixed band")


def accounting(records, mode):
    observations = [
        list(zip(r["actual"], r["arms"][mode]["band"], strict=True)) for r in records
    ]
    seconds = sorted(r["arms"][mode]["seconds"] for r in records)
    return dict(
        band=band_score([v for q in observations for v in q]),
        by_lead=[band_score(q) for q in zip(*observations, strict=True)],
        simultaneous=sum(all(lo <= y <= hi for y, (lo, hi) in q) for q in observations),
        resources={
            "p50_ms": median(seconds) * 1000,
            "p95_ms": seconds[-1] * 1000,
            "total_ms": math.fsum(seconds) * 1000,
            "max_rss_kib": max(r["arms"][mode]["peak"] for r in records),
        },
    )


def evaluate(source, seq, p, rows):
    require(all(set(r["results"]) == set(trial.MODES) for r in rows), "Complete arms")
    reduced = [
        {**r, "results": {k: r["results"][k] for k in trial.pt.MODES}} for r in rows
    ]
    records = base.replay(seq, p, reduced)
    local = compare(seq, p, records)
    references = {
        "initial": local["first"],
        "initial_single": local["first_single"],
        "hindsight_pair": local["best_observed_pair"],
    }
    for j, (row, r) in enumerate(zip(rows, records, strict=True)):
        t = row["t"]
        errors = losses(seq, p, t)
        for k, name in references.items():
            r["mae"][k] = fmean(errors[name])
        for k, choice in zip(trial.FIXED, trial.SPEC["fixed"][source], strict=True):
            arm = row["results"][k]
            audit_fixed(arm, seq, p, j, t, choice)
            r["mae"][k] = fmean(errors[choice])
            r["arms"][k] = arm
    methods = {}
    for k in records[0]["mae"]:
        values = [r["mae"][k] for r in records]
        methods[k] = {
            "mae": fmean(values),
            "annual": [fmean(values[i : i + 2]) for i in range(0, 16, 2)],
        }
        if k in trial.MODES:
            methods[k].update(accounting(records, k))
    return {
        "period": p,
        "cases": len(records),
        "slowest_case": max(r["elapsed"] for r in rows),
        "pairs": dict(Counter(r["selection"] for r in records)),
        "singles": dict(Counter(r["single"] for r in records)),
        "references": references,
        "methods": methods,
    }


def contrast(group, candidate, control):
    def compute(i=None):
        def error(name):
            r = methods[name]
            return r["mae"] if i is None else r["annual"][i]

        deltas = []
        counts = Counter()
        for code, methods in group.items():
            a, b = error(candidate), error(control)
            counts["wins" if a < b else "ties" if a == b else "losses"] += 1
            if b > 0:
                deltas.append((code, 100 * (1 - a / b), 1))
        result = {k: counts[k] for k in ("wins", "ties", "losses")}
        result.update(
            relative_n=len(deltas),
            saved_percent=fmean(x for _, x, _ in deltas) if deltas else None,
        )
        if i is None:
            result["interval"] = interval(deltas)
        return result

    return {**compute(), "annual": [compute(i) for i in range(8)]}


def aggregate(results):
    summaries = {}
    for source, policy in trial.SPEC["donor_policy"].items():
        group = {
            name: r["methods"]
            for name, r in results.items()
            if name.split("-")[0] == source
        }
        comparisons = [
            (PAIR, SINGLE),
            (TWO, ONE),
            (PAIR, TWO),
            (SINGLE, ONE),
            (PAIR, "initial"),
            (SINGLE, "initial_single"),
            (PAIR, "hindsight_pair"),
            (policy, PAIR),
            (policy, SINGLE),
            *((PAIR, k) for k in ("rolling", "phase", "prequential", *base.NAMES)),
            *((PAIR, "without_" + k) for k in base.NAMES),
        ]
        summaries[source] = {
            "countries": len(group),
            "policy": policy,
            "comparisons": {
                a + "_vs_" + b: contrast(group, a, b) for a, b in comparisons
            },
            "median_country_ms": {
                k: median(r[k]["resources"]["p50_ms"] for r in group.values())
                for k in trial.MODES
            },
            "paired_origins": sum(
                v
                for name, r in results.items()
                if name.startswith(source + "-")
                for k, v in r["pairs"].items()
                if "+" in k
            ),
        }
    return summaries


def score():
    start = time.monotonic()
    grid, receipt = trial.pin()
    require(receipt == json.loads(trial.PLAN.read_text()), "Plan")
    sealed = json.loads((trial.WORK / "seal.json").read_text())
    paths = {k: trial.WORK / (k + ".json") for k in grid}
    require(
        sealed["plan"] == digest(trial.PLAN)
        and sealed["hashes"] == {k: digest(f) for k, f in paths.items()}
        and 0 <= sealed["setup"] < 300,
        "Seal",
    )
    require(
        not any(
            k in (trial.ROOT / "server.log").read_text()
            for k in ("eu26_private_121", str(trial.ROOT))
        ),
        "Disclosure",
    )
    development = {key: donor(key) for key in trial.HASHES}
    results = {
        name: evaluate(name.split("-")[0], seq, p, json.loads(paths[name].read_text()))
        for name, (p, seq) in grid.items()
    }
    summary = aggregate(results)
    require(
        max(r["slowest_case"] for r in results.values())
        + sealed["setup"]
        + time.monotonic()
        - start
        < 300,
        "Budget",
    )
    return {
        "receipt": sealed,
        "development": development,
        "summary": summary,
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
