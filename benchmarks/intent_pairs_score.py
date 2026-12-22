"""Audit the fixed ID recovery task after verifying every prediction file."""

import json
from pathlib import Path
from statistics import median

import intent_pairs as trial
from belebele_score import classify
from check import HERE, LOCK, digest, require, verify
from pair_floor_fit import retain
from paired import interval

b = trial.b
FIRST, SECOND, TEAM = trial.ARMS
TARGET = "consensus_floor"
ALONE = "minilm_floor"
METHODS = (*trial.ARMS, ALONE, TARGET, "lexical", "defer")
TOTALS = (
    "sources",
    "available",
    "accepted",
    "correct",
    "wrong",
    "missed",
    "loss",
    "on_missing",
    "steps",
    "loads",
    "seconds",
)


def project(calls, floor):
    require(set(calls) == set(trial.ARMS) and floor[0] == 50, "Arms")
    links = {}
    for arm, row in calls.items():
        edges = row["evidence"]
        n = 4 if arm == TEAM else 3
        require(
            all(
                len(edge) == n and all(-1 <= c <= 1 for c in edge[2:]) for edge in edges
            ),
            "Cosines",
        )
        links[arm] = [e[:2] for e in edges]
    links[ALONE] = [e[:2] for e in calls[SECOND]["evidence"] if e[2] >= floor[1] / 100]
    links[TARGET] = retain(calls[TEAM]["evidence"], *floor)
    return links


def block(group, rows, calls, floor):
    a, c = group
    links = project(calls, floor)
    links["defer"] = []
    links["lexical"] = b.bitext.lexical(
        [rows["en"][k] for k in a], [rows["pt"][k] for k in c]
    )
    counts, hits, errors = {}, {}, {}
    for k in METHODS:
        row = calls.get({ALONE: SECOND, TARGET: TEAM}.get(k, k))
        counts[k], hits[k], errors[k] = classify(a, c, links[k])
        counts[k].update(
            {
                name: row[name] if row else None
                for name in ("seconds", "peak", "steps", "loads")
            }
        )
    pairs = {}
    for k in METHODS:
        if k == TARGET:
            continue
        pairs[k] = {
            "gained": len(hits[TARGET] - hits[k]),
            "lost": len(hits[k] - hits[TARGET]),
            "added_errors": len(errors[TARGET] - errors[k]),
            "removed_errors": len(errors[k] - errors[TARGET]),
            "common_errors": len(errors[k] & errors[TARGET]),
            "saved": counts[k]["loss"] - counts[TARGET]["loss"],
        }
    return {"methods": counts, "compared_to": pairs}


def summary(blocks):
    methods, contrasts = {}, {}
    for k in METHODS:
        rows = [block["methods"][k] for block in blocks]
        sums = {
            key: sum(r[key] for r in rows)
            if all(r[key] is not None for r in rows)
            else None
            for key in TOTALS
        }
        n, h, t = sums["accepted"], sums["correct"], sums["available"]
        methods[k] = {
            **sums,
            "coverage": n / sums["sources"],
            "recall": h / t if t else None,
            "precision": h / n if n else None,
            "deciding_blocks": sum(r["accepted"] > 0 for r in rows),
            "peak": max(r["peak"] for r in rows) if sums["loads"] else None,
            "p50": median(r["seconds"] for r in rows) if sums["seconds"] else None,
            "p95": max(r["seconds"] for r in rows) if sums["seconds"] else None,
        }
        if k != TARGET:
            deltas = [block["compared_to"][k] for block in blocks]
            changes = [
                (i, r["saved"], rows[i]["sources"]) for i, r in enumerate(deltas)
            ]
            contrasts[k] = {
                **{name: sum(r[name] for r in deltas) for name in deltas[0]},
                "interval": interval(changes),
            }
    return {"methods": methods, "contrasts": contrasts, "blocks": blocks}


def gates(results):
    m = results["partial"]["methods"][TARGET]
    return {
        "precision": bool(m["accepted"] and m["correct"] * 100 >= 98 * m["accepted"]),
        "every_block": m["deciding_blocks"] == b.BLOCKS,
        "lower_loss": all(
            r["saved"] > 0 for r in results["partial"]["contrasts"].values()
        ),
        "disjoint": results["disjoint"]["methods"][TARGET]["accepted"] == 0,
    }


def score():
    verify()
    plan = b.read(trial.PLAN)
    groups, rows, scenarios = trial.inventory()
    require(
        plan["protocol"] == LOCK
        and plan["adapter"] == digest(Path(trial.__file__))
        and all(
            digest(HERE / name) == sha
            for files in ("helpers", "additional")
            for name, sha in plan[files].items()
        )
        and plan["partition"] == b.seal(groups)
        and plan["rows"] == b.seal(rows)
        and plan["scenarios"] == scenarios
        and trial.receipt() == b.read(trial.ROOT / "seal")
        and plan["floor"] == b.read(trial.FIT)["arms"]["both"]["minimum"],
        "Integrity",
    )
    data = [b.read(trial.ROOT / f"{i}.json") for i in range(b.BLOCKS)]
    require(
        all(
            set(r["cases"]) == set(trial.p.VIEWS)
            and 0 < r["elapsed"] < plan["case_seconds"]
            for r in data
        ),
        "Blocks",
    )
    results = {
        v: summary(
            [
                block(g[v], rows, r["cases"][v], plan["floor"])
                for g, r in zip(groups, data, strict=True)
            ]
        )
        for v in trial.p.VIEWS
    }
    return {
        "protocol": LOCK,
        "plan": digest(trial.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(trial.ROOT / "seal"),
        "stdio": sorted({r["protocol"] for r in data}),
        "elapsed": [r["elapsed"] for r in data],
        "results": results,
        "gates": gates(results),
        "scope": "Real align requests via MCP. Floors applied by evaluator, costs count original analysis once per arm, no cost for filtering included. Lexical and defer timed costs unmeasured. Intervals resample eight blocks, positive saved is better for filtered consensus. p95 equals maximum. Not a complete audit of execution safety. No promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
