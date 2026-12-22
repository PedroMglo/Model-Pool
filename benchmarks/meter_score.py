"""Evaluate the sealed consumer run independently of the MCP's numerical code."""

import json
import math
from collections import Counter
from statistics import median

import meter_trial as trial
from check import digest, require
from horizon_trial import save

from model_pool_mcp.qualification import seal


def check_rate(r, x):
    a = sum(x) + 1
    b = len(x) + 2 - a
    require(
        (r["alpha"], r["beta"]) == (a, b)
        and math.isclose(r["mean"], a / (a + b), rel_tol=1e-12),
        "Posterior parameters",
    )
    n = a + b - 1
    for z, target in zip(r["interval_95"], (0.025, 0.975), strict=True):
        require(0 < z < 1, "Interval")
        cdf = math.fsum(
            math.comb(n, k) * z**k * (1 - z) ** (n - k) for k in range(a, n + 1)
        )
        require(abs(cdf - target) < 1e-10, "Binomial tail")


def tukey(r, x):
    ordered = sorted(x)
    require(len(x) == 96, "Quartile size")
    q1 = (ordered[23] + 3 * ordered[24]) / 4
    q3 = (3 * ordered[71] + ordered[72]) / 4
    lo, hi = (q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1))
    require(
        all(
            math.isclose(a, b, abs_tol=1e-8)
            for a, b in zip(r["bounds"], (lo, hi), strict=True)
        )
        and r["anomalies"]
        == [{"record": i + 1, "value": v} for i, v in enumerate(x) if v < lo or v > hi],
        "Quartiles or indices",
    )
    return [h["record"] - 1 for h in r["anomalies"]]


def headroom(r, p, cap):
    require(
        len(p) == 6
        and r["capacity"] == cap
        and all(
            math.isclose(a, cap - b, abs_tol=1e-8)
            for a, b in zip(r["headroom"], p, strict=True)
        )
        and r["exceeded_steps"] == [i + 1 for i, v in enumerate(p) if v > cap],
        "Headroom",
    )


def score_one(row, data, lang):
    _, i, cap, fault = row["key"]
    require(row["input"] == seal(data), "Mismatched inputs")
    p, out = row["preview"], row["out"]
    goal = trial.GOALS.get(cap, cap)
    expected = trial.steps(cap)
    ex = out["execution"]
    ev = out.get("evidence", [])
    ids = [e["id"] for e in ev]
    selected = (
        p["status"] == "preview"
        and all(r.get("plan", {}).get("steps") == [goal] for r in (p, out))
        and ex["steps"] == expected
    )
    language = all(r.get("plan", {}).get("language") == lang for r in (p, out))
    ok = out["status"] == "ok"
    r = out.get("result")
    require(
        not ok
        or (
            r
            and out["answer"]
            and ev
            and len(set(ids)) == len(ids)
            and all(e["provenance"]["engine"] for e in ev)
        ),
        "Empty success",
    )
    if ok and selected:
        require(
            [e["capability"] for e in ev] == expected
            and out["result_evidence"][goal] == ids
            and all(e["depends_on"] == ids[:j] for j, e in enumerate(ev)),
            "Evidence chain",
        )
    require(
        ex["steps"] in ([], expected)
        and not ex["models_loaded"]
        and not ex["generative_calls"],
        "Forbidden execution",
    )
    plain = {
        "i": i,
        "fault": fault,
        "selected": selected,
        "language": language,
        "status": out["status"],
        "result": seal(r),
        "trace": seal(ev),
        "wall": row["wall"],
        "case": row["case"],
        "peak": row["peak"],
        "workers": int(bool(ex["steps"]) and cap != "anomalies"),
    }
    if not (ok and selected):
        return plain
    if cap == "estimate_rate":
        check_rate(r, data["values"])
        plain["checked"] = True
    if cap == "anomalies":
        flags = tukey(r, data["values"])
        plain.update(target=48 in flags, others=len(set(flags) - {48}))
    if cap == "detect_anomalies":
        flags = r["anomalies"]
        require(
            len(r["scores"]) == 96
            and all(math.isfinite(v) for v in r["scores"])
            and flags == [i for i, s in enumerate(r["scores"]) if s < 0]
            and r["method"] == "bidirectional_analogs_v1",
            "Temporal flags",
        )
        plain.update(target=48 in flags, others=len(set(flags) - {48}))
    return plain


def cost(items):
    times = sorted(r["wall"] for r in items)
    return {
        "seconds": sum(times),
        "p50": median(times),
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "max_case": max(r["case"] for r in items),
        "peak": max(r["peak"] for r in items),
    }


def forecast_stats(rows, seq, cap):
    limit = sorted(seq[:840])[797]
    metrics = []
    for row in rows:
        t = trial.STARTS[row["i"]]
        actual = seq[t : t + 6]
        require(len(actual) == 6, "Incomplete horizon")
        metrics.append(
            {
                "actual": max(actual) > limit,
                **{
                    name: {
                        "mae": sum(abs(a - b) for a, b in zip(actual, p, strict=True))
                        / 6,
                        "excess": max(p) > limit,
                    }
                    for name, p in (
                        ("engine", row["prediction"]),
                        ("last", [seq[t - 1]] * 6),
                        ("day", seq[t - 24 : t - 18]),
                    )
                },
            }
        )
    return metrics


def evaluate(grid, lang, raw):
    groups = {origin: {cap: [] for cap in trial.PROMPTS} for origin in trial.SERIES}
    forecasts = {}
    for row, (key, data) in zip(raw, trial.tasks(grid), strict=True):
        require(key == row["key"], "Population or order")
        origin, i, cap, _ = key
        s = score_one(row, data, lang)
        if s["status"] == "ok" and s["selected"]:
            r = row["out"]["result"]
            if cap == "forecast":
                forecasts[origin, i] = r["forecast"]
                require(
                    len(r["forecast"]) == 6
                    and all(math.isfinite(v) for v in r["forecast"]),
                    "Forecast",
                )
                s["prediction"] = r["forecast"]
            elif cap == "capacity_plan":
                if (origin, i) in forecasts:
                    headroom(r, forecasts[origin, i], data["capacity"])
                    s["checked"] = True
                s["prediction"] = [data["capacity"] - v for v in r["headroom"]]
        groups[origin][cap].append(s)
    for origin, g in groups.items():
        for cap, items in g.items():
            details = {"items": items, "cost": cost(items)}
            if cap in ("forecast", "capacity_plan"):
                valid = [r for r in items if "prediction" in r]
                metrics = forecast_stats(valid, grid[trial.SERIES[origin]], cap)
                for r, m in zip(valid, metrics, strict=True):
                    del r["prediction"]
                    r["future"] = m
            g[cap] = details
    return groups


def main():
    plan = json.loads(trial.PLAN.read_text())
    lock = json.loads((trial.ROOT / "commit.json").read_text())
    require(
        lock["plan"] == digest(trial.PLAN) and set(lock["files"]) == {"pt", "en"},
        "Commit",
    )
    paths = {k: trial.ROOT / (k + ".json") for k in lock["files"]}
    for k, path in paths.items():
        require(
            digest(path) == lock["files"][k]["hash"]
            and Counter((trial.ROOT / (k + ".events")).read_text().splitlines())
            == lock["files"][k]["events"],
            "Predictions or trace changed",
        )
    grid = trial.energy.load()
    require(trial.pin(grid) == plan, "Environment changed")
    data = {
        k: evaluate(grid, k, json.loads(path.read_text())) for k, path in paths.items()
    }
    save(trial.REPORT, {"lock": lock, "groups": data, "promotion": False})
    print(digest(trial.REPORT))


if __name__ == "__main__":
    main()
