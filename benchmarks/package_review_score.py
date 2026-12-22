"""Check both critical variants by exhaustive enumeration of small review queues."""

import json
from pathlib import Path

import package_review as p
from check import HERE, LOCK, digest, require


def read(path):
    return json.loads(path.read_text())


def evaluate(case, row):
    w, v, cap = case["weights"], case["values"], case["capacity"]
    require(
        set(row["arms"]) == {"capped", "base"} and 0 < row["elapsed"] < p.LIMIT,
        "Output",
    )
    result = {
        "group": case["group"],
        "percent": case["percent"],
        "items": len(w),
        "capacity": cap,
        "elapsed": row["elapsed"],
    }
    for arm, limit in (("base", len(w)), ("capped", p.SLOTS)):
        data = row["arms"][arm]
        chosen = data["indices"]
        require(
            data["parity"] == [True] * 3
            and data["denials"] == 1
            and 0 < data["seconds"] <= row["elapsed"]
            and 0 < data["peak"] <= p.LIMITS["max_mib"] * 1024,
            "Bounds and parity",
        )
        require(
            all(type(i) is int and 0 <= i < len(w) for i in chosen)
            and len(set(chosen)) == len(chosen) <= limit
            and sum(w[i] for i in chosen) <= cap,
            "Selection",
        )
        value = sum(v[i] for i in chosen)
        require(value == data["value"] == p.optimum(w, v, cap, limit), "Optimality")
        result[arm] = {
            "files": value,
            "selected": len(chosen),
            "blocks": sum(w[i] for i in chosen),
            "seconds": data["seconds"],
            "peak": data["peak"],
        }
    result["greedy"] = p.greedy(w, v, cap, p.SLOTS)
    result["truncate"] = sum(
        sorted((v[i] for i in row["arms"]["base"]["indices"]), reverse=True)[: p.SLOTS]
    )
    require(
        max(result["greedy"], result["truncate"])
        <= result["capped"]["files"]
        <= result["base"]["files"],
        "Baselines",
    )
    return result


def summarize(rows):
    return {
        "cases": len(rows),
        "over_slots": sum(x["base"]["selected"] > p.SLOTS for x in rows),
        "optimum": sum(x["capped"]["files"] for x in rows),
        "baselines": {
            k: {
                "files": sum(x[k] for x in rows),
                "wins": sum(x["capped"]["files"] > x[k] for x in rows),
            }
            for k in ("greedy", "truncate")
        },
        "verified": 8 * len(rows),
        "denied": 2 * len(rows),
        "peak": max(x[k]["peak"] for x in rows for k in ("capped", "base")),
        "seconds": {k: sum(x[k]["seconds"] for x in rows) for k in ("capped", "base")},
    }


def score():
    plan = read(p.PLAN)
    items = read(p.ROOT / "items")
    require(
        plan["protocol"] == LOCK
        and plan["adapter"] == digest(Path(p.__file__))
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and p.receipt() == read(p.ROOT / "seal")
        and p.seal(items) == plan["inventory"]
        and plan["tasks"] == p.seal(list(p.cases(items))),
        "Receipt",
    )
    rows = [
        evaluate(case, read(p.ROOT / str(i))) for i, case in enumerate(p.cases(items))
    ]
    return {
        "plan": digest(p.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(p.ROOT / "seal"),
        "summary": {
            str(percent): summarize([x for x in rows if x["percent"] == percent])
            for percent in (15, 50)
        },
        "rows": rows,
        "scope": "Local supplement to Q07. One installation corpus, two dependent capacities. Review slots simulated. Wins count capped solver gains over each heuristic. Per-arm timing for analyze only.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
