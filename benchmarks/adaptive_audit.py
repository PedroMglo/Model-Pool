"""Reconstruct the adaptive decision from sealed outputs of four other arms."""

import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import adaptive_trial as study
import link_cost_audit as audit
from alignment_calibration import strata
from cascade_effect import contrast, predictions, read
from check import HERE, LOCK, digest, require
from paired import interval

from model_pool_mcp.qualification import seal

ALL = [*study.ARMS, "defer_all"]


def replay(folder, name, tag, rows, policy):
    """Use only other arms to predict which links should be accepted."""
    counts = Counter()
    costs = {p: Counter() for p in (10, 53, 69, 110, 806)}
    for kind, i, left, right in study.runner.groups(rows):
        if kind != tag:
            continue

        def record(arm, i=i):
            return read(folder / f"{name}-{tag}-{i}-{arm}.json")

        arms = {
            k: record(k) for k in ("consensus", "e5-small", "cascade", "assignment")
        }
        links = {k: set(map(tuple, r["links"])) for k, r in arms.items()}
        fixed = []
        for k in ("cascade", "assignment"):
            require(arms[k]["review"]["reason"] == "reviewed", "Peer required")
            fixed.append(links[k] - set(map(tuple, arms[k]["added"])))
        require(fixed[0] == fixed[1], "Different anchors")
        layers = strata(
            links["consensus"],
            links["e5-small"],
            fixed[0],
            links["cascade"],
            links["assignment"],
        )
        observed = record("adaptive")
        require(
            observed["conflicts"] == arms["assignment"]["review"]["conflicts"], "Veto"
        )
        for t, edges in layers.items():
            expected = edges if t in policy["eligible"] else set()
            require(
                set(map(tuple, observed["groups"].get(t, []))) == expected,
                "Tier replay",
            )
            counts[t] += len(edges)
            counts[t + "_correct"] += sum(left[x] == right[y] for x, y in edges)
        for price, total in costs.items():
            accepted = set().union(
                *(v for k, v in layers.items() if price <= policy["max_error_cost"][k])
            )
            if price == study.PRICE:
                require(
                    accepted == set(map(tuple, observed["links"])), "Adaptive replay"
                )
            flags, _ = audit.classify(left, right, accepted)
            total.update(flags.values())
    return {
        "strata": dict(counts),
        "projections": {str(p): dict(c) for p, c in costs.items()},
    }


def summarize(outputs):
    summary = audit.summarize(outputs)
    chosen = audit.pairs(outputs["adaptive"][1])
    summary["adaptive_vs"] = {
        k: contrast(chosen, audit.pairs(v[1]))
        for k, v in outputs.items()
        if k != "adaptive"
    }
    return summary


def report():
    original = HERE / "results/adaptive.json"
    data = read(original)
    spec, items = study.inventory()
    pin = read(study.PLAN)
    require(
        pin["protocol"] == LOCK
        and data["receipt"] == pin
        and spec == pin["sources"]
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["seal"] == seal({k: digest(study.WORK / k / "seal") for k in items}),
        "Plan mismatch",
    )
    receipts = {
        name: predictions(study.WORK / name, study.PLAN)["files"] for name in items
    }
    used = {k: set() for k in items}
    summaries = {}
    for tag, key in (("complete", "results"), ("missing", "stress")):
        merged = {k: ({}, {}) for k in ALL}
        apps = {}
        for name, rows in items.items():
            folder = study.WORK / name
            group = data[key][name]
            with (
                patch.object(audit, "ALL", ALL),
                patch.object(audit.trial, "WORK", folder),
            ):
                outputs = audit.load_group(name, tag, rows, group, receipts[name])
            for kind, i, _, _ in study.runner.groups(rows):
                if kind == tag:
                    used[name].update(
                        f"{name}-{tag}-{i}-{arm}.json" for arm in study.ARMS
                    )
            check = replay(folder, name, tag, rows, pin["selection"])
            stats = summarize(outputs)
            require(
                stats["counts"]["adaptive"] == check["projections"]["10"],
                "Cost projection",
            )
            require(
                all(check["strata"][k] == v for k, v in group["tiers"].items()),
                "Tier totals",
            )
            apps[name] = {**stats, **check}
            for k, (flags, links) in outputs.items():
                require(not (merged[k][0].keys() & flags.keys()), "Duplicate origin")
                merged[k][0].update(flags)
                merged[k][1].update(links)
        pooled = summarize(merged)
        pooled["saving_interval"] = {
            k: interval(
                [
                    (
                        name,
                        r["prices"]["10"][k] - r["prices"]["10"]["adaptive"],
                        r["cases"],
                    )
                    for name, r in apps.items()
                ]
            )
            for k in ALL
            if k != "adaptive"
        }
        pooled["projections"] = {
            p: dict(
                sum((Counter(a["projections"][p]) for a in apps.values()), Counter())
            )
            for p in next(iter(apps.values()))["projections"]
        }
        pooled["strata"] = dict(
            sum((Counter(a["strata"]) for a in apps.values()), Counter())
        )
        summaries[tag] = {"applications": apps, "pooled": pooled}
    require(all(set(receipts[k]) == v for k, v in used.items()), "Unexpected evidence")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "source": digest(original),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "link_cost_audit.py",
                "cascade_effect.py",
                "alert_cost.py",
                "paired.py",
            )
        },
        "scope": "Post-seal audit. Independent link accounting by source and reconstruction using four controls. Savings in units of deferred available matches per source, descriptive bootstrap by application. Prices rescore fixed links. Projections filter tiers retrospectively, without measuring model execution or adding independent observations. Center-only counts include rejected candidates. Missing uses the same sources.",
        "results": summaries,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
