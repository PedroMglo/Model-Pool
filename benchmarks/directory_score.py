"""Evaluate the frozen private directory without publishing its contents."""

import json
from collections import Counter

import directory_trial as p
from belebele_score import classify, ratio
from check import HERE, LOCK, digest, require

b = p.b


def exact(a, b):
    ca, cb = Counter(a), Counter(b)
    right = {x: j for j, x in enumerate(b)}
    return [[i, right[x]] for i, x in enumerate(a) if ca[x] == cb[x] == 1]


def strict(row):
    counts = Counter((i // 3, j // 3) for i, j in row.get("fields", []))
    require(
        sorted(map(list, counts)) == row["links"]
        and all(n in (2, 3) for n in counts.values()),
        "Support",
    )
    return [[i, j] for i, j in row["links"] if counts[i, j] == 3]


def gate(results):
    key = "grouped/consensus"
    partial = results["partial"]
    return {
        "lower_loss": all(
            partial[key]["loss"] < v["loss"]
            for k, v in partial.items()
            if k != key and not k.startswith("strict/")
        ),
        "precision": all(
            (results[v][key]["precision"] or 0) >= 0.98 for v in ("partial", "complete")
        ),
        "disjoint": results["disjoint"][key]["accepted"] == 0,
    }


def score():
    plan = b.read(p.PLAN)
    entries = b.read(p.ROOT / "inputs.json")
    groups = p.views(entries)
    require(
        p.receipt() == b.read(p.ROOT / "seal")
        and plan["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and digest(p.ROOT / "inputs.json") == plan["snapshot"]
        and b.seal(groups) == plan["split"]
        and plan["rule"] == p.RULE,
        "Integrity",
    )
    results = {}
    costs = {}
    for view, sides in groups.items():
        rows = b.read(p.ROOT / view)["results"]
        require(
            set(rows) == {m + "/" + a for a in p.ARMS for m in p.MODES}, "Missing arms"
        )
        methods = {
            "defer": [],
            "name": exact(*p.columns(entries, sides, "names")),
            "lexical": b.bitext.lexical(*p.columns(entries, sides, "joined")),
        }
        costs[view] = {}
        for key, row in rows.items():
            mode, arm = key.split("/")
            grouped = mode == "grouped"
            workers = 2 if arm == "consensus" else 1
            require(
                not row.get("error")
                and row["controls"] == 1 + int(grouped)
                and row.get("parity", [])
                == [True]
                * (3 if view == "partial" and key == "grouped/" + p.r.ARM else 0)
                and row["steps"]
                == 1
                + workers
                * sum((len(col) + 15) // 16 for col in p.columns(entries, sides, mode))
                and row["loads"] == workers * 2
                and row["seconds"] > 0,
                "Invalid run",
            )
            costs[view][key] = {
                k: row[k] for k in ("steps", "seconds", "loads", "controls", "peak")
            }
            costs[view][key]["parity"] = len(row.get("parity", []))
            methods[key] = row["links"]
            if grouped:
                methods["strict/" + arm] = strict(row)
        results[view] = {}
        for k, links in methods.items():
            s = classify(*sides, links)[0]
            results[view][k] = {
                **s,
                "precision": ratio(s["correct"], s["accepted"]),
                "coverage": s["accepted"] / s["sources"],
            }
    return {
        "plan": digest(p.PLAN),
        "seal": digest(p.ROOT / "seal"),
        "costs": costs,
        "results": results,
        "gates": gate(results),
        "scope": "Dependent views of a small local catalogue. Strict uses grouped fields without extra inference. Model times exclude controls, preview, and parity. Evaluation only.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
