"""Audit one-to-one field support without reading the correct alternative."""

import json
from collections import Counter
from pathlib import Path

import option_fields as p
from belebele_score import classify, ratio
from check import HERE, LOCK, digest, require
from paired import interval

b = p.b
MODES = (*p.METHODS, "shared", "rotated")
TOTALS = (
    "sources",
    "available",
    "accepted",
    "correct",
    "wrong",
    "missed",
    "on_missing",
    "loss",
)


def support(chunk, links, rotate=False):
    """Count distinct reciprocal field links inside each proposed record pair."""
    left = sorted(i for i, _ in chunk)
    right = sorted(j for _, j in chunk)
    n = 4 * len(chunk)
    require(
        len(links) == len({i for i, _ in links}) == len({j for _, j in links})
        and all(0 <= i < n and 0 <= j < n for i, j in links),
        "Field indices",
    )
    counts = Counter(
        (left[i // 4], right[(j // 4 + int(rotate)) % len(right)]) for i, j in links
    )
    return [counts[i, j] for i, j in chunk]


def block(i, view, keys, output):
    prior = b.read(b.WORK / f"{i}.json")["cases"][view]["consensus"]
    links = prior["links"]
    counts = {k: [] for k in MODES}
    costs = {k: Counter() for k in p.METHODS}
    for j, (chunk, rows) in enumerate(zip(p.chunks(links), output, strict=True)):
        require(set(rows) == set(p.METHODS), "Arms")
        shared = None
        for arm, row in rows.items():
            require(
                row.get("controls") == 1
                and len(row.get("parity", []))
                == (3 if view == "partial" and i == j == 0 else 0),
                "Controls",
            )
            cost = costs[arm]
            cost.update(
                {
                    "calls": 1,
                    "controls": 1,
                    "errors": int(bool(row.get("error"))),
                    "seconds": row["seconds"],
                    "parity": len(row.get("parity", [])),
                    "mismatch": row.get("parity", []).count(False),
                    "loads": row.get("loads") or 0,
                    "steps": row["steps"],
                    "unknown": int(row.get("loads") is None),
                }
            )
            matches = set(map(tuple, row["links"]))
            require(len(matches) == len(row["links"]), "Duplicate")
            counts[arm].extend(support(chunk, matches))
            shared = matches if shared is None else shared & matches
        counts["shared"].extend(support(chunk, shared))
        counts["rotated"].extend(support(chunk, rows[p.PRIMARY]["links"], True))
    results = {}
    for mode, scores in counts.items():
        results[mode] = {
            str(k): classify(
                *keys, [edge for edge, n in zip(links, scores, strict=True) if n >= k]
            )[0]
            for k in range(1, 5)
        }
    return {
        "prior": {k: prior[k] for k in ("seconds", "steps", "loads")},
        "cost": costs,
        "methods": results,
    }


def summarize(blocks, controls, view):
    summary = {}
    for mode in MODES:
        summary[mode] = {}
        for minimum in map(str, range(1, 5)):
            scores = [r["methods"][mode][minimum] for r in blocks]
            totals = {k: sum(r[k] for r in scores) for k in TOTALS}
            prior = controls["blocks"][view]
            savings = [
                (i, r["consensus"]["agreement"]["loss"] - s["loss"], s["sources"])
                for i, (r, s) in enumerate(zip(prior, scores, strict=True))
            ]
            summary[mode][minimum] = {
                **totals,
                "precision": ratio(totals["correct"], totals["accepted"]),
                "coverage": totals["accepted"] / totals["sources"],
                "blocks_passing": sum(
                    r["accepted"] > 0 and 100 * r["correct"] >= 98 * r["accepted"]
                    for r in scores
                ),
                "saved_vs_agreement": sum(v for _, v, _ in savings),
                "saved_per_source_interval": interval(savings),
            }
    costs = {}
    for arm in p.METHODS:
        total = Counter()
        for row in blocks:
            total.update(row["cost"][arm])
        costs[arm] = dict(total)
    return {
        "controls": controls["results"][view]["consensus"],
        "methods": summary,
        "cost": costs,
        "prior": {
            k: sum(r["prior"][k] for r in blocks) for k in ("seconds", "steps", "loads")
        },
        "maximum_steps": max(
            r["prior"]["steps"] + sum(v["steps"] for v in r["cost"].values())
            for r in blocks
        ),
    }


def gates(results, rule):
    a = results["partial"]
    r = a["methods"][rule["provider"]][str(rule["minimum"])]
    z = results["disjoint"]["methods"][rule["provider"]][str(rule["minimum"])]
    return {
        "precision": (r["precision"] or 0) >= 0.98,
        "every_block": r["blocks_passing"] == b.BLOCKS,
        "disjoint": not z["accepted"],
        "lower_loss": r["loss"]
        < min(
            [r["available"]]
            + [
                a["controls"][k]["loss"]
                for k in ("options", "agreement", "question", "combined")
            ]
        ),
        "budget": all(
            x["maximum_steps"] <= rule["ceiling_steps_per_view"]
            for x in results.values()
        ),
        "valid": all(
            not (c["errors"] or c["mismatch"] or c["unknown"])
            for x in results.values()
            for c in x["cost"].values()
        ),
    }


def score():
    plan = b.read(p.PLAN)
    controls = p.old.score()
    groups, fields = p.inventory()
    require(
        plan["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and p.receipt() == b.read(p.ROOT / "seal")
        and controls == b.read(p.CONTROL)
        and plan["control"] == digest(p.CONTROL)
        and b.seal(fields) == plan["fields"]
        and b.seal(groups) == plan["groups"]
        and plan["proposals"]
        == b.seal([p.proposals(i, v) for i in range(b.BLOCKS) for v in p.q.VIEWS]),
        "Receipt",
    )
    blocks = {v: [] for v in p.q.VIEWS}
    for i, group in enumerate(groups):
        data = b.read(p.ROOT / str(i))
        require(
            0 < data["elapsed"] < p.LIMIT and set(data["cases"]) == set(p.q.VIEWS),
            "Batch",
        )
        for view in p.q.VIEWS:
            blocks[view].append(block(i, view, group[view], data["cases"][view]))
    results = {v: summarize(rows, controls, v) for v, rows in blocks.items()}
    return {
        "plan": digest(p.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(p.ROOT / "seal"),
        "gates": gates(results, plan["primary"]),
        "results": results,
        "blocks": blocks,
        "scope": "Real offline reciprocal align on separate values for frozen earlier proposals. Previous proposal costs and new audit costs are from different runs. Shared counts require the exact same option links. Rotated shifts target record membership by one per batch. Diagnostic only.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
