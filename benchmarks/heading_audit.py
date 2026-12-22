"""Post hoc error audit. Compare digit groups without inferring quantities or units."""

import json
import re
from collections import Counter
from pathlib import Path

import commerce_trial as c
from check import HERE, digest, require

k = c.k
b = k.b


def digits(text):
    return sorted(re.findall(r"[0-9]+", text))


def conflict(left, right):
    a, z = digits(left[0]), digits(right[0])
    numeric = all(
        digits(x) and not any(ch.isalpha() for ch in x)
        for row in (left, right)
        for x in row[1:]
    )
    return {"digits": a != z, "numeric_fields": numeric and a != z}


def classify(name, keys, cols, row, stats, errors):
    for group in ("links", "suggestions"):
        for link in row[group]:
            i, j = link["source_index"], link["target_index"]
            left, right = cols[0][i * 5 : i * 5 + 5], cols[1][j * 5 : j * 5 + 5]
            a, z = keys[0][i], keys[1][j]
            status = "wrong" if a != z else "correct"
            if a != z:
                errors.add((name, a, z))
            stats[group + "_" + status] += 1
            for method, blocked in conflict(left, right).items():
                if blocked:
                    stats[group + "_" + method + "_" + status] += 1


def score():
    data = b.read(HERE / "results/keyed.json")
    cases, _ = k.inventory()
    groups = {name: k.old.inputs(name)[1] for name in k.NAMES}
    require(
        data["receipt"] == k.receipt() == b.read(k.WORK / "seal")
        and b.seal(cases) == b.read(k.PLAN)["inputs"],
        "Replay",
    )
    results = {name: Counter() for name in k.NAMES}
    errors = set()
    for j, (name, i, view, cols) in enumerate(cases):
        classify(
            name,
            groups[name][i][view],
            cols,
            b.read(k.WORK / str(j))["row"],
            results[name],
            errors,
        )
    for name, stats in results.items():
        stats["distinct_errors"] = sum(n == name for n, _, _ in errors)
        total = data["results"][name]
        require(
            sum(x["correct"] for x in total.values()) == stats["links_correct"]
            and sum(x["true_suggestions"] for x in total.values())
            == stats["suggestions_correct"],
            "Replay totals",
        )
    current = b.read(HERE / "results/commerce.json")
    require(
        current["receipt"] == c.receipt() == b.read(c.WORK / "seal"), "New subjects"
    )
    groups, values, _ = c.inventory()
    require(
        b.seal(groups) == b.read(c.PLAN)["partition"]
        and digest(c.DATA) == b.read(c.PLAN)["inputs"],
        "Partition",
    )
    distinct = set()
    for view in c.t.VIEWS:
        stats = Counter()
        for i, group in enumerate(groups):
            keys = group["cases"][view]
            raw = b.read(c.WORK / str(i))["cases"][view]
            cols = [
                [x for key in side for x in values[lang][key]]
                for lang, side in zip(c.h.SOURCES, keys, strict=True)
            ]
            classify("commerce", keys, cols, raw["review"], stats, distinct)
            a, z = [set(map(tuple, raw[arm]["links"])) for arm in c.ARMS[1:]]
            joint = {
                (r["source_index"], r["target_index"])
                for name in ("links", "suggestions")
                for r in raw["review"][name]
            }
            stats["changed_vs_union"] += len(joint ^ k.old.unopposed(a, z))
            for u, v in a & z:
                if keys[0][u] != keys[1][v]:
                    stats["shared_error"] += 1
                    stats["shared_error_with_discordant_digits"] += int(
                        digits(cols[0][5 * u]) != digits(cols[1][5 * v])
                    )
        results["commerce_" + view] = stats
    return {
        "adapter": digest(Path(__file__)),
        "studies": {
            name: digest(HERE / f"results/{name}.json")
            for name in ("commerce", "keyed")
        },
        "results": results,
        "commerce_distinct_errors": len(distinct),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
