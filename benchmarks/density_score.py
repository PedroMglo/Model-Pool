"""Audit the sealed field-only transactions. Score composite strategies separately."""

import json
from collections import Counter

import density_trial as trial
from check import HERE, LOCK, digest, require
from commerce_audit import groups, recount
from history_score import controls
from paired import interval

b, c, d = trial.b, trial.c, trial.d
PRIMARY = d.ARMS[0] + "/selective"


def audit(i, view, keys, values, calls):
    require(set(calls) == set(d.ARMS), "Arms")
    rows = [calls[a] for a in d.ARMS]
    for row in rows:
        require(
            0 < row["peak"] <= 3500 * 1024
            and row["controls"] == 2
            and row["steps"] == 17
            and row["loads"] == 2
            and row["parity"] == 3 * int(i == 0 and view == "half")
            and 0 < row["seconds"] <= 120
            and groups(row["fields"]) == set(map(tuple, row["links"])),
            "Execution or support",
        )
    cols = [
        [x for key in side for x in values[lang][key]]
        for lang, side in zip(c.h.SOURCES, keys, strict=True)
    ]
    result = d.audit(keys, cols, rows)
    for k, edges in controls(keys, values).items():
        if k in ("exact", "lexical_fields", "defer"):
            result["methods"][k] = Counter(**recount(keys, edges))
    require(
        all(v["available"] == trial.VIEWS[view] for v in result["methods"].values()),
        "Translation count",
    )
    return result


def summarize(blocks):
    methods = {}
    differences = {}
    for name in blocks[0]["methods"]:
        total = Counter()
        samples = []
        for i, row in enumerate(blocks):
            x = row["methods"][name]
            total.update(x)
            samples.append(
                (i, x["loss"] - row["methods"][PRIMARY]["loss"], x["sources"])
            )
        methods[name] = total
        if name != PRIMARY:
            differences[name] = {
                "delta": sum(s for _, s, _ in samples) / total["sources"],
                "interval": interval(samples),
            }
    buckets = {}
    for row in blocks:
        for name, stats in row["buckets"].items():
            buckets.setdefault(name, Counter()).update(stats)
    return {"methods": methods, "saved_per_source": differences, "buckets": buckets}


def gates(results):
    positive = [results[k]["methods"] for k, v in trial.VIEWS.items() if v]
    primary = [r["methods"][PRIMARY] for r in results.values()]
    union = [r["methods"]["union"] for r in results.values()]
    return {
        "beats_solos_and_defer": all(
            m[PRIMARY]["loss"] < m[k]["loss"]
            for m in positive
            for k in (*d.ARMS, "defer")
        ),
        "precision_each": all(
            not m[PRIMARY]["below_precision"] and not m[PRIMARY]["no_proposals"]
            for m in positive
        ),
        "zero_density": results["none"]["methods"][PRIMARY]["wrong"] == 0,
        "fewer_calls": sum(m["two_calls"] for m in primary)
        < sum(m["two_calls"] for m in union),
        "loss_vs_union": sum(m["loss"] for m in primary)
        <= sum(m["loss"] for m in union),
    }


def score():
    pin = b.read(trial.PLAN)
    receipt = b.read(trial.WORK / "seal")
    require(
        pin["lock"] == LOCK
        and receipt == trial.receipt()
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["inputs"] == digest(trial.DATA),
        "Receipt",
    )
    items, values, _, _ = trial.inventory()
    require(b.seal(items) == pin["partition"], "Inventory")
    blocks = {v: [] for v in trial.VIEWS}
    for i, group in enumerate(items):
        data = b.read(trial.WORK / str(i))
        cases = data["cases"]
        require(
            data["protocol"] == "2025-11-25"
            and cases.keys() == trial.VIEWS.keys()
            and sum(r["seconds"] for calls in cases.values() for r in calls.values())
            <= data["elapsed"]
            <= pin["case_seconds"],
            "Case",
        )
        for view, rows in blocks.items():
            rows.append(
                {
                    "subject": group["subject"],
                    **audit(i, view, group["cases"][view], values, cases[view]),
                }
            )
    results = {v: summarize(rows) for v, rows in blocks.items()}
    return {
        "receipt": receipt,
        "primary": PRIMARY,
        "results": results,
        "blocks": blocks,
        "gates": gates(results),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
