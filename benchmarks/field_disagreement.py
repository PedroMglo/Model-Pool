"""Post hoc paired audit of two field matchers. No inference and no promotion."""

import json
from collections import Counter
from pathlib import Path

import commerce_trial as c
from check import HERE, LOCK, digest, require
from commerce_audit import recount, unopposed
from heading_audit import conflict
from keyed_guard import GUARD

from model_pool_mcp.alignment_policy import required_support

b, old, t = c.b, c.k.old, c.t
ARMS = (t.BASE, t.PEER)


def evidence():
    cases, _ = c.k.inventory()
    require(b.seal(cases) == b.read(c.k.PLAN)["inputs"], "Earlier headings")
    columns = {(name, i, v): cols for name, i, v, cols in cases}
    for name in c.k.NAMES:
        root, groups, _, _ = old.inputs(name)
        for i, group in enumerate(groups):
            cases = b.read(root / str(i))["cases"]
            for v in t.VIEWS:
                keys = group[v]
                yield (
                    name,
                    v,
                    keys,
                    columns[name, i, v],
                    [cases[v][t.name("fields", a, 0)] for a in ARMS],
                )
    groups, values, _ = c.inventory()
    require(
        digest(c.DATA) == b.read(c.PLAN)["inputs"]
        and b.seal(groups) == b.read(c.PLAN)["partition"]
        and c.receipt()
        == b.read(c.WORK / "seal")
        == b.read(HERE / "results/commerce.json")["receipt"],
        "New subjects",
    )
    for i, group in enumerate(groups):
        cases = b.read(c.WORK / str(i))["cases"]
        for v, keys in group["cases"].items():
            cols = [
                [x for k in side for x in values[lang][k]]
                for lang, side in zip(c.h.SOURCES, keys, strict=True)
            ]
            yield "commerce", v, keys, cols, [cases[v][a] for a in ARMS]


def policies(links, cols):
    """Decide on the first list alone whether to pay for a second opinion."""
    lengths = [len(x) // 5 for x in cols]
    threshold = required_support(GUARD, *lengths)
    a, z = links
    union = unopposed(a | z)
    yield "consensus", a & z, (0, 1)
    yield "union", union, (0, 1)
    for j, k in enumerate(ARMS):
        first = links[j]
        yield k, first, (j,)
        if len(first) < threshold:
            selected = set()
            used = (j,)
        elif len(first) == min(lengths):
            selected = first
            used = (j,)
        else:
            selected = union
            used = (j, 1 - j)
        yield k + "/supported", first if len(first) >= threshold else set(), (j,)
        yield k + "/selective", selected, used
        safe = {
            (u, v)
            for u, v in selected
            if not conflict(cols[0][5 * u : 5 * u + 5], cols[1][5 * v : 5 * v + 5])[
                "numeric_fields"
            ]
        }
        yield k + "/numeric", safe, used


def audit(keys, cols, rows):
    require([5 * len(x) for x in keys] == list(map(len, cols)), "Records")
    links = [set(map(tuple, row["links"])) for row in rows]
    a, z = links
    require(
        all(len(l) == len(row["links"]) for l, row in zip(links, rows, strict=True)),
        "Duplicates",
    )
    united = unopposed(a | z)
    buckets = {
        "both": a & z,
        "e5_only": united - z,
        "minilm_only": united - a,
        "contested": (a | z) - united,
    }
    parts = {}
    for bucket, pairs in buckets.items():
        right = sum(keys[0][u] == keys[1][v] for u, v in pairs)
        parts[bucket] = Counter(correct=right, wrong=len(pairs) - right)
    methods = {}
    for method, chosen, used in policies(links, cols):
        counts = recount(keys, chosen)
        costs = {
            f: sum(rows[i][f] for i in used) for f in ("loads", "steps", "seconds")
        }
        require(0 < costs["steps"] <= 64 and 0 < costs["seconds"] <= 120, "Budget")
        methods[method] = Counter(
            **counts,
            **costs,
            blocks=1,
            two_calls=int(len(used) == 2),
            below_precision=int(
                0 < counts["accepted"]
                and 100 * counts["correct"] < 98 * counts["accepted"]
            ),
            no_proposals=int(not chosen),
        )
    return {"buckets": parts, "methods": methods}


def score():
    data = {}
    for study, v, keys, cols, rows in evidence():
        case = audit(keys, cols, rows)
        batch = data.setdefault(study, {}).setdefault(v, {})
        for category, d in case.items():
            for name, stats in d.items():
                batch.setdefault(category, {}).setdefault(name, Counter()).update(stats)
    return {
        "protocol": LOCK,
        "script": digest(Path(__file__)),
        "inputs": {name: digest(HERE / f"results/{name}.json") for name in data},
        "helpers": {
            name: digest(HERE / name)
            for name in (
                "field_ablation.py",
                "heading_audit.py",
                "keyed_guard.py",
                "commerce_audit.py",
                "commerce_trial.py",
                "keyed_trial.py",
            )
        },
        "guard": GUARD,
        "scope": "Counterfactual on known lists. E5 and MiniLM match the four fields independently. Discard contested endpoints. Partial and disjoint views reuse sources. Belebele views also reuse fields. Costs sum original stdio calls only. No timing for the simulated controller.",
        "results": data,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
