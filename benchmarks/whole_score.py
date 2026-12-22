"""Evaluate the effect of a second encoder while holding field competitors fixed."""

import json
from collections import Counter
from pathlib import Path

import whole_trial as t
from belebele_score import classify, ratio
from check import LOCK, digest, require
from paired import interval

b = t.b
PRIMARY = "consensus/" + t.BASE
SOLOS = [k + "/" + k for k in t.f.METHODS]


def undo(i, v, keys, k, row):
    orders = [t.order(i, v, n, len(side), k) for n, side in enumerate(keys)]

    def translate(pair, scale):
        require(
            all(
                0 <= idx < len(order) * scale
                for order, idx in zip(orders, pair, strict=True)
            ),
            "Indices",
        )
        return tuple(
            order[idx // scale] * scale + idx % scale
            for order, idx in zip(orders, pair, strict=True)
        )

    records = {translate(pair, 1) for pair in row["links"]}
    fields = {translate(pair, 4) for pair in row["fields"]}
    for matches, raw in ((records, row["links"]), (fields, row["fields"])):
        require(
            len(raw)
            == len(matches)
            == len({a for a, _ in matches})
            == len({z for _, z in matches}),
            "One-to-one",
        )
    counts = Counter((a // 4, z // 4) for a, z in fields)
    require(set(counts) == records and all(n == 4 for n in counts.values()), "Support")
    return records, fields


def check_run(mode, arm, k, i, v, keys, row):
    fields = mode == "fields"
    lengths = [len(x) * (4 if fields else 1) for x in keys]
    count = 1 if arm != "consensus" else 2
    require(
        not row.get("error")
        and row["seconds"] > 0
        and 0 < row["peak"] <= b.bitext.POLICY["max_mib"] * 1024
        and row["steps"] == 1 + count * sum((n + 15) // 16 for n in lengths)
        and row["loads"] == count * sum((n + 127) // 128 for n in lengths)
        and row["controls"] == 1 + int(fields)
        and row.get("parity", 0)
        == (3 if fields and i == k == 0 and arm == t.BASE and v == "partial" else 0),
        "Invalid call",
    )
    if not fields:
        require(row["links"] == t.q.p.prior(i, v, arm)["links"], "Question drift")


def difference(components, solo, team):
    a, old, wrong = components[solo]
    z, new, errors = components[team]
    return {
        "recovered": len(new - old),
        "lost": len(old - new),
        "shared_correct": len(old & new),
        "prevented": len(wrong - errors),
        "introduced": len(errors - wrong),
        "shared_errors": len(errors & wrong),
        "saved": a["loss"] - z["loss"],
    }


def measure(i, view, keys, rows):
    require(set(rows) == {t.name(*x) for x in t.TASKS}, "Arms")
    charges = Counter()
    for task in t.TASKS:
        row = rows[t.name(*task)]
        check_run(*task, i, view, keys, row)
        charges.update(
            {
                k: row.get(k, 0)
                for k in ("steps", "seconds", "loads", "controls", "parity")
            }
        )
        charges["calls"] += 1
    base = undo(i, view, keys, 0, rows[t.name("fields", t.BASE, 0)])
    for k in (1, 2):
        rec, fields = undo(i, view, keys, k, rows[t.name("fields", t.BASE, k)])
        charges["order_runs"] += 1
        charges["changed_records"] += len(base[0] ^ rec)
        charges["changed_fields"] += len(base[1] ^ fields)
    parts = {}
    for verifier in t.f.METHODS:
        field = rows[t.name("fields", verifier, 0)]
        links, _ = undo(i, view, keys, 0, field)
        for proposal in ("none", *t.ARMS):
            used = [field]
            selected = links
            if proposal != "none":
                question = rows[t.name("question", proposal, 0)]
                used.append(question)
                selected = links & set(map(tuple, question["links"]))
            info, good, bad = classify(*keys, selected)
            info.update(
                {k: sum(z[k] for z in used) for k in ("steps", "seconds", "loads")}
            )
            require(info["steps"] <= t.LIMIT, "Budget")
            parts[proposal + "/" + verifier] = info, good, bad
    deltas = {k: difference(parts, k, PRIMARY) for k in SOLOS}
    deltas["peer_verifier"] = difference(parts, SOLOS[1], "consensus/" + t.PEER)
    return {
        "observed": charges,
        "methods": {k: x[0] for k, x in parts.items()},
        "deltas": deltas,
    }


def summarize(rows):
    observed = Counter()
    for row in rows:
        observed.update(row["observed"])
    methods = {}
    for name in rows[0]["methods"]:
        data = [r["methods"][name] for r in rows]
        totals = Counter()
        for d in data:
            totals.update(d)
        methods[name] = {
            **totals,
            "precision": ratio(totals["correct"], totals["accepted"]),
            "coverage": totals["accepted"] / totals["sources"],
            "max_steps": max(x["steps"] for x in data),
            "passing": sum(
                x["accepted"] > 0 and 100 * x["correct"] >= 98 * x["accepted"]
                for x in data
            ),
        }
    changes = {}
    for name in rows[0]["deltas"]:
        total = Counter()
        units = []
        for i, row in enumerate(rows):
            d = row["deltas"][name]
            total.update(d)
            units.append((i, d["saved"], row["methods"][PRIMARY]["sources"]))
        changes[name] = {**total, "saved_per_source_interval": interval(units)}
    return {"observed": observed, "methods": methods, "deltas": changes}


def gates(results):
    part = results["partial"]
    primary = part["methods"][PRIMARY]
    return {
        "precision": primary["passing"] == b.BLOCKS,
        "disjoint": not results["disjoint"]["methods"][PRIMARY]["accepted"],
        "loss": primary["loss"]
        < min([primary["available"]] + [part["methods"][k]["loss"] for k in SOLOS]),
        "replication": all(
            part["deltas"][k]["saved_per_source_interval"][0] > 0 for k in SOLOS
        ),
        "stable": all(
            not (v["observed"]["changed_fields"] or v["observed"]["changed_records"])
            for v in results.values()
        ),
    }


def score():
    plan = b.read(t.PLAN)
    groups, fields = t.f.inventory()
    require(
        plan["protocol"] == LOCK
        and plan["adapter"] == digest(Path(t.__file__))
        and all(digest(t.HERE / k) == v for k, v in plan["helpers"].items())
        and plan["reference"] == digest(t.OLD)
        and t.quota_score.score() == b.read(t.OLD)
        and plan["groups"] == b.seal(groups)
        and plan["fields"] == b.seal(fields)
        and t.receipt() == b.read(t.ROOT / "seal"),
        "Integrity",
    )
    blocks = {v: [] for v in t.VIEWS}
    for i, group in enumerate(groups):
        data = b.read(t.ROOT / str(i))
        require(
            0 < data["elapsed"] < t.SECONDS and set(data["cases"]) == set(t.VIEWS),
            "Case",
        )
        for view in t.VIEWS:
            blocks[view].append(measure(i, view, group[view], data["cases"][view]))
    results = {v: summarize(rows) for v, rows in blocks.items()}
    return {
        "plan": digest(t.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(t.ROOT / "seal"),
        "primary": PRIMARY,
        "results": results,
        "blocks": blocks,
        "gates": gates(results),
        "scope": "Whole lists with shared per-encoder field competitors. Question results match earlier runs. Fields alone and intersections are evaluator compositions. Times sum calls per method without controls. Deltas compare primary with both solos. Peer verifier compares consensus then MiniLM to MiniLM alone. Known data, no promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
