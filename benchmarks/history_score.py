"""Audit comparative alignment, keeping unaccepted review suggestions separate."""

import json
import time
from collections import Counter
from statistics import median

import field_rescue as replay
import history_trial as trial
from check import require
from paired import interval

t, b = trial.t, trial.b
BASE, PEER = t.BASE, t.PEER
SOLO = BASE + "/single"
OTHER = PEER + "/single"
PRIMARY = BASE + "/rescue"
CONTROLS = (
    SOLO,
    OTHER,
    "exact",
    "lexical_questions",
    "lexical_fields",
    "lexical_both",
    "defer",
)


def exact(left, right):
    a, z = Counter(left), Counter(right)
    return {(i, right.index(x)) for i, x in enumerate(left) if a[x] == z[x] == 1}


def controls(keys, values):
    q = trial.columns(keys, values, False)
    fields = trial.columns(keys, values, True)
    options = [
        [tuple(side[i : i + 4]) for i in range(0, len(side), 4)] for side in fields
    ]
    lexical = set(map(tuple, b.bitext.lexical(*q)))
    associations = Counter((i // 4, j // 4) for i, j in b.bitext.lexical(*fields))
    matching = {key for key, v in associations.items() if v == 4}
    return {
        "defer": set(),
        "lexical_questions": lexical,
        "lexical_fields": matching,
        "lexical_both": matching & lexical,
        "exact": exact(*options),
    }


def verify_rows(rows, keys, i, view):
    require(set(rows) == {t.name(*x) for x in trial.TASKS}, "Arms")
    links = {}
    charges = {}
    for mode, arm, k in trial.TASKS:
        row = rows[t.name(mode, arm, k)]
        field = mode == "fields"
        lengths = [len(x) * (4 if field else 1) for x in keys]
        parity = i == 0 and view == "partial"
        require(
            not row.get("error")
            and 0 < row["peak"] <= b.bitext.POLICY["max_mib"] * 1024
            and 0 < row["seconds"] <= b.config(arm)["policy"]["max_seconds"]
            and row["steps"] == 1 + sum((n + 15) // 16 for n in lengths)
            and row["loads"] == sum((n + 127) // 128 for n in lengths)
            and row["controls"] == 1 + int(field)
            and (
                row["parity"] == 3 * int(parity)
                if field
                else row.get("parity", []) == [True] * (3 * int(parity))
            ),
            "Execution",
        )
        code = (mode, arm)
        if field:
            pairs = replay.original.undo(i, view, keys, k, row)[0]
        else:
            pairs = set(map(tuple, row["links"]))
            require(len(pairs) == len(row["links"]), "Unique")
        replay.classify(*keys, pairs)
        links[code] = pairs
        charges[code] = row
    return links, charges


def variants(links):
    for primary, peer in ((BASE, PEER), (PEER, BASE)):
        q = ("question", primary)
        f = ("fields", primary)
        z = ("fields", peer)
        other = ("question", peer)
        first = links[q] & links[f]
        team, extra = replay.rescue(links[q], links[f], links[z])
        used = [q, f, z] if extra else [q, f]
        yield primary + "/questions", links[q], [q]
        yield primary + "/fields", links[f], [f]
        yield primary + "/single", first, [q, f]
        yield primary + "/other", links[q] & links[z], [q, z]
        yield primary + "/agreement", first & links[z], [q, f, z] if first else [q, f]
        yield primary + "/rescue", team, used
        yield (
            primary + "/checked",
            first | (team & links[other]),
            [*used, other] if team - first else used,
        )
    yield "consensus", set.intersection(*links.values()), list(links)


def review(keys, selected, links):
    additions = selected[PRIMARY] - selected[SOLO]
    confirmed = links["question", PEER]
    ordered = sorted(
        additions, key=lambda x: (x not in confirmed, b.seal(["review-v1", *x]), x)
    )
    seen = set(ordered[:5])
    return {
        "proposed": len(additions),
        "true": replay.classify(*keys, additions)[0]["correct"],
        "reviewed": len(seen),
        "true_reviewed": replay.classify(*keys, seen)[0]["correct"],
        "confirmed": len(additions & confirmed),
        "accepted": 0,
    }


def measure(i, view, keys, values, rows):
    links, charges = verify_rows(rows, keys, i, view)
    parts = {}
    selected = {}
    for name, pairs, used in variants(links):
        info, good, bad = replay.classify(*keys, pairs)
        info.update(
            {k: sum(charges[z][k] for z in used) for k in ("steps", "seconds", "loads")}
        )
        require(info["steps"] <= t.LIMIT and len(set(used)) == len(used), "Budget")
        parts[name] = info, good, bad
        selected[name] = pairs
    for name, pairs in controls(keys, values).items():
        parts[name] = replay.classify(*keys, pairs)
    require(selected[SOLO] <= selected[PRIMARY], "Replacement")
    return {
        "methods": {k: x[0] for k, x in parts.items()},
        "deltas": {
            k: replay.original.difference(parts, k, PRIMARY)
            for k in parts
            if k != PRIMARY
        },
        "review": review(keys, selected, links),
        "calls": [
            {
                k: row[k]
                for k in ("steps", "loads", "peak", "seconds", "cold", "controls")
            }
            for row in rows.values()
        ],
    }


def summarize(blocks):
    totals = {}
    comparison = {}
    review_counts = Counter()
    for r in blocks:
        review_counts.update(r["review"])
    for name in blocks[0]["methods"]:
        data = [r["methods"][name] for r in blocks]
        counts = Counter()
        for row in data:
            counts.update(row)
        totals[name] = {
            **counts,
            "precision": replay.ratio(counts["correct"], counts["accepted"]),
            "coverage": counts["accepted"] / counts["sources"],
            "passing": sum(
                x["accepted"] > 0 and x["correct"] * 100 >= x["accepted"] * 98
                for x in data
            ),
            "max_steps": max(x["steps"] for x in data) if "steps" in counts else None,
        }
        if name != PRIMARY:
            d = Counter()
            units = []
            for r in blocks:
                delta = r["deltas"][name]
                d.update(delta)
                units.append(
                    (r["subject"], delta["saved"], r["methods"][PRIMARY]["sources"])
                )
            comparison[name] = {**d, "interval": interval(units)}
    return {"methods": totals, "changes": comparison, "review": dict(review_counts)}


def gates(results, n):
    part = results["partial"]
    primary = part["methods"][PRIMARY]
    return {
        "precision": primary["passing"] == n,
        "loss": all(primary["loss"] < part["methods"][k]["loss"] for k in CONTROLS),
        "intervals": all(part["changes"][k]["interval"][0] > 0 for k in (SOLO, OTHER)),
        "disjoint": results["disjoint"]["methods"][PRIMARY]["accepted"] == 0,
    }


def score():
    start = time.monotonic()
    groups, values, pin = trial.pin()
    require(pin == b.read(trial.PLAN), "Plan")
    receipt = b.read(trial.WORK / "seal")
    require(
        receipt == {**trial.receipt(len(groups)), "setup": receipt["setup"]}
        and receipt["setup"] >= 0,
        "Seal",
    )
    blocks = {v: [] for v in t.VIEWS}
    elapsed = []
    for i, group in enumerate(groups):
        raw = b.read(trial.WORK / str(i))
        require(set(raw["cases"]) == set(t.VIEWS) and raw["elapsed"] > 0, "Views")
        elapsed.append(raw["elapsed"])
        for v in t.VIEWS:
            blocks[v].append(
                {
                    "subject": group["subject"],
                    **measure(i, v, group["cases"][v], values, raw["cases"][v]),
                }
            )
    calls = [x for view in blocks.values() for r in view for x in r["calls"]]
    require(sum(c["cold"] for c in calls) == trial.JOBS, "Cold calls")
    results = {v: summarize(rows) for v, rows in blocks.items()}
    require(
        max(elapsed) + receipt["setup"] + time.monotonic() - start < t.SECONDS, "Time"
    )
    return {
        "receipt": receipt,
        "primary": PRIMARY,
        "results": results,
        "blocks": blocks,
        "gates": gates(results, len(groups)),
        "elapsed": elapsed,
        "latency": {
            k: median(c["seconds"] for c in calls if c["cold"] == flag)
            for k, flag in (("first", True), ("subsequent", False))
        },
        "scope": "Joint offline composition on selected Global-MMLU subjects. All inferred links come from stdio, controls and review queue from evaluator. Simulated review precision uses labels only after sealing. No additional decisions accepted, no promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
