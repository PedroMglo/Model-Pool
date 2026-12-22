"""Evaluate the sealed consumer decisions with all rejected requests retained."""

import json

import banking_trial as bank
import clinc_trial as trial
import clinc_vectors as build
import paired
from banking_score import decisions
from check import digest, require


def utility(row, method):
    vote = row["labels"][method]
    if vote is None:
        return -int(row["intent"] != build.OUTSIDE)
    return 0 if vote == row["intent"] else -10


def measure(known, outside, method):
    local = decisions(known, method)
    false = sum(r["labels"][method] is not None for r in outside)
    total = local["correct"] + local["wrong"] + false
    return {
        "supported": local,
        "unsupported_false": false,
        "unsupported_withheld": len(outside) - false,
        "pooled_precision": local["correct"] / total if total else None,
        "pooled_coverage": total / (len(known) + len(outside)),
        "cost": {w: v + int(w) * false for w, v in local["cost"].items()},
    }


def savings(left, right, a, b, loss_a, loss_b):
    require([r["id"] for r in left] == [r["id"] for r in right], "Order")
    pair = paired.paired(
        [
            (r["intent"], utility(r, a), utility(s, b))
            for r, s in zip(left, right, strict=True)
        ]
    )
    require(pair["delta"] == (loss_a - loss_b) / len(left), "Loss")
    return pair


def qualifies(row):
    return row["pooled_precision"] is not None and row["pooled_precision"] >= 0.98


def summarize(rows):
    known = [r for r in rows if r["intent"] != build.OUTSIDE]
    outside = [r for r in rows if r["intent"] == build.OUTSIDE]
    hits = {k: sum(r["intent"] in r["top"][k] for r in known) for k in bank.METHODS}
    methods = {k: measure(known, outside, k) for k in bank.DECIDERS}
    primary = methods[trial.PRIMARY]
    controls = [k for k in trial.SINGLES if qualifies(methods[k])]
    gains = {
        k: savings(
            rows,
            rows,
            k,
            trial.PRIMARY,
            methods[k]["cost"]["10"],
            primary["cost"]["10"],
        )
        for k in trial.CONTROLS
    }
    return {
        "eligible": len(known),
        "unsupported": len(outside),
        "hit_at_8": hits,
        "methods": methods,
        "savings": gains,
        "qualifying_singles": controls,
        "signal": qualifies(primary)
        and primary["unsupported_false"] < methods["cascade"]["unsupported_false"]
        and bool(controls)
        and all(gains[k]["interval"] and gains[k]["interval"][0] > 0 for k in controls),
    }


def population(rows):
    reports = {arm: summarize(data) for arm, data in rows.items()}
    gains = {
        k: savings(
            rows["known"],
            rows["plus"],
            k,
            k,
            reports["known"]["methods"][k]["cost"]["10"],
            reports["plus"]["methods"][k]["cost"]["10"],
        )
        for k in bank.DECIDERS
    }
    return {"arms": reports, "savings_with_outside_examples": gains}


def report():
    parts = trial.verify()
    data = trial.load(parts)
    gold = trial.targets(parts, "test")
    reference = set(map(build.base.normalize, parts["passage"].values()))
    ids = [
        {"id": i, "intent": gold[i], "overlap": build.base.normalize(q) in reference}
        for i, q in parts["query"].items()
    ]
    require(sum(r["overlap"] for r in ids) == 2, "Duplicates")
    rows = {
        arm: [
            {**r, **proposal}
            for r, proposal in zip(ids, details.pop("guesses"), strict=True)
        ]
        for arm, details in data.pop("arms").items()
    }
    views = {
        "full": population(rows),
        "disjoint": population(
            {k: [r for r in v if not r["overlap"]] for k, v in rows.items()}
        ),
    }
    return {
        **data,
        "proposals": digest(trial.FILE),
        "views": views,
        "replication_signal": all(v["arms"]["known"]["signal"] for v in views.values()),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, allow_nan=False, indent=2))
