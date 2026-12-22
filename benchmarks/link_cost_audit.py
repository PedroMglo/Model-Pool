"""Audit row-level tradeoffs after sealing. Never publish catalog strings."""

import json
from collections import Counter
from pathlib import Path

import link_cost_trial as trial
from alert_cost import frontier
from cascade_effect import contrast, predictions, read
from check import HERE, LOCK, digest, require
from paired import interval

from model_pool_mcp.qualification import seal

ALL = [*trial.runner.ARMS, "defer_all"]


def classify(sources, targets, links):
    """Independently price each source instead of using margin totals."""
    available = set(targets)
    require(available <= set(sources), "Target outside source pool")
    chosen = {}
    seen = set()
    for i, j in links:
        require(
            type(i) is int
            and type(j) is int
            and 0 <= i < len(sources)
            and 0 <= j < len(targets)
            and i not in chosen
            and j not in seen,
            "Invalid pair",
        )
        chosen[i] = targets[j]
        seen.add(j)
    labels = {}
    for i, src in enumerate(sources):
        if src in available:
            label = (
                "deferred"
                if i not in chosen
                else "correct"
                if chosen[i] == src
                else "wrong"
            )
        else:
            label = "spurious" if i in chosen else "withheld"
        labels[src] = label
    return labels, {sources[i]: dst for i, dst in chosen.items()}


def load_group(name, track, rows, summary, files):
    outputs = {}
    used = {}
    for arm in ALL:
        labels, links = {}, {}
        for tag, i, left, right in trial.runner.groups(rows):
            if tag != track:
                continue
            if arm == "defer_all":
                pairs = []
            else:
                key = f"{name}-{track}-{i}-{arm}.json"
                used[key] = files[key]
                record = read(trial.WORK / key)
                require(not record.get("error"), "Failed batch cannot be priced")
                pairs = record["links"]
            flags, pairs = classify(left, right, pairs)
            require(not (labels.keys() & flags.keys()), "Repeated row")
            labels.update(flags)
            links.update(pairs)
        require(labels.keys() == rows.keys(), "Population")
        c = Counter(labels.values())
        if arm != "defer_all":
            actual = summary["methods"][arm]
            require(
                c["correct"] == actual["correct"]
                and c["spurious"] == actual["false_on_missing"]
                and c["wrong"] + c["spurious"] == actual["false_links"]
                and len(links) == actual["accepted"]
                and c["withheld"] + c["spurious"] == len(rows) - actual["targets"],
                "Outcomes",
            )
            for price in trial.PRICES:
                require(
                    c["deferred"] + price * (c["wrong"] + c["spurious"])
                    == summary["loss"][arm][str(price)],
                    "Row loss",
                )
        else:
            require(c["deferred"] == summary["defer_all"], "Defer all")
        outputs[arm] = (labels, links)
    require(seal(used) == summary["evidence"], "Group evidence")
    return outputs


def pairs(links):
    return {i for i, j in links.items() if i == j}, {
        (i, j) for i, j in links.items() if i != j
    }


def summarize(outputs):
    counts = {k: Counter(v[0].values()) for k, v in outputs.items()}
    terms = {k: (r["deferred"], r["wrong"] + r["spurious"]) for k, r in counts.items()}
    costs = {
        str(p): {k: d + p * e for k, (d, e) in terms.items()} for p in trial.PRICES
    }
    claims = {k: pairs(v[1]) for k, v in outputs.items()}
    unique = {
        k: len(hit - set().union(*(h for j, (h, _) in claims.items() if j != k)))
        for k, (hit, _) in claims.items()
    }
    return {
        "cases": len(outputs["assignment"][0]),
        "counts": counts,
        "prices": costs,
        "minimum_loss_intervals": frontier(terms),
        "exclusive_hits": unique,
        "assignment_vs": {
            k: contrast(claims["assignment"], v)
            for k, v in claims.items()
            if k != "assignment"
        },
    }


def report():
    original = HERE / "results/link-cost.json"
    data = read(original)
    receipt = predictions(trial.WORK, trial.PLAN)
    audit, items = trial.inventory()
    require(
        read(trial.PLAN) == data["receipt"]
        and digest(trial.WORK / "seal") == data["seal"]
        and audit == data["receipt"]["sources"]
        and all(digest(HERE / k) == v for k, v in data["receipt"]["helpers"].items()),
        "Plan mismatch",
    )
    summaries = {}
    for tag, key in (("complete", "results"), ("missing", "stress")):
        merged = {k: ({}, {}) for k in ALL}
        apps = {}
        for name, rows in items.items():
            observations = load_group(
                name, tag, rows, data[key][name], receipt["files"]
            )
            apps[name] = summarize(observations)
            for k, (flags, links) in observations.items():
                require(not (merged[k][0].keys() & flags.keys()), "Duplicate origin")
                merged[k][0].update(flags)
                merged[k][1].update(links)
        pooled = summarize(merged)
        pooled["assignment_saving_interval"] = {
            k: interval(
                [
                    (
                        name,
                        r["prices"]["10"][k] - r["prices"]["10"]["assignment"],
                        r["cases"],
                    )
                    for name, r in apps.items()
                ]
            )
            for k in ALL
            if k != "assignment"
        }
        summaries[tag] = {"applications": apps, "pooled": pooled}
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "source": digest(original),
        "helpers": {
            k: digest(HERE / k)
            for k in ("cascade_effect.py", "alert_cost.py", "paired.py")
        },
        "scope": "Independent row accounting on sealed pairs. Match credit only for the true target. A spurious link uses a source with no available target. Closed minimum-loss intervals, null upper end unbounded. Descriptive paired savings per eligible source with whole-application bootstrap. The missing track reuses the same applications.",
        "results": summaries,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
