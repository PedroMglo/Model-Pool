"""Count wrong and missed assignments, and audit abstention by hidden overlap."""

import json
from collections import Counter, defaultdict
from statistics import median

import center_audit as independent
import overlap_gate_trial as trial
import reciprocal_score as evaluate
from anchor_score import assess
from check import digest, require
from squad_context import read


def recount(left, right, predictions):
    actions = {
        m: evaluate.actions(left, right, links) for m, links in predictions.items()
    }
    sets = {
        m: independent.outcome(left, right, links) for m, links in predictions.items()
    }
    primary = trial.PRIMARY
    for name, row in sets.items():
        stats = evaluate.measure(actions[name])
        require(
            stats["correct"] == len(row["correct"])
            and stats["wrong"] == len(row["wrong"])
            and stats["on_missing"] == len(row["missing"])
            and stats["skipped"] == len(row["omitted"])
            and stats["loss"] == 10 * len(row["wrong"]) + len(row["omitted"]),
            "Count discrepancy",
        )
        contrast = independent.contrast(sets[primary], row)
        require(
            all(
                contrast[k] == v
                for k, v in evaluate.contrast(actions[primary], actions[name]).items()
            ),
            "Unpaired contrast",
        )
    return actions


def verdict(panels, totals):
    counts = Counter()
    for (app, view), row in panels.items():
        available = trial.dev.VIEWS[view]
        require(row["available"] == available, "Truth count")
        accepted = row["accepted"]
        if available <= 32:
            counts["low"] += 1
            counts["low_rejected"] += int(not accepted)
        else:
            counts["high"] += 1
            counts["high_kept"] += int(bool(accepted))
        counts["coverage_failures"] += int(available >= 64 and accepted < 40)
        counts["precision_failures"] += int(50 * row["wrong"] > accepted)
        counts["disjoint_links"] += accepted if not available else 0
    require(counts["low"] == 18 and counts["high"] == 24, "Panel counts")
    counts["low_recall"] = counts["low_rejected"] / counts["low"]
    counts["high_recall"] = counts["high_kept"] / counts["high"]
    counts["failed_to_beat"] = sum(v <= totals[0] for v in totals[1:])
    counts["detector_pass"] = min(counts["low_recall"], counts["high_recall"]) >= 0.95
    counts["alignment_pass"] = not any(
        counts[k]
        for k in (
            "coverage_failures",
            "precision_failures",
            "disjoint_links",
            "failed_to_beat",
        )
    )
    return dict(counts)


def score():
    pin = trial.pin()
    build = trial.build
    output = read(trial.PRED)
    require(
        pin == read(trial.PLAN)
        and read(trial.SEAL)
        == {
            "plan": digest(trial.PLAN),
            "output": digest(trial.PRED),
            "index": digest(build.build.WORK / "seal"),
        },
        "Sealed links",
    )
    _, rows = build.build.inventory()
    _, cost = trial.prior.index(rows)
    require(
        output["cost"] == cost
        and cost["elapsed"] <= 1200
        and all(
            r["analyze"] == 180
            and r["parity"] == 72
            and r["texts"] == 2880
            and 0 < r["peak_kib"] <= 3500 * 1024
            for r in cost["costs"].values()
        ),
        "Build costs",
    )
    totals = defaultdict(lambda: defaultdict(list))
    timings = defaultdict(list)
    by_locale = defaultdict(lambda: defaultdict(dict))
    locales = {a: loc for loc, apps in build.SOURCES.items() for a in apps}
    for app, block, view, x, y in trial.dev.panels(rows):
        section = output["panels"].pop(f"{app}/{block}/{view}")
        links = section["controls"].copy()
        require(
            set(links) == set(pin["controls"])
            and set(section["methods"]) == set(pin["arms"] | pin["reference"]),
            "Arms",
        )
        timings["controls_combined"].append(section["control_seconds"])
        for name, method in section["methods"].items():
            links[name] = method["links"]
            timings[name].append(method["seconds"])
            if name in pin["arms"]:
                enough = method["eligible"] >= method["required"]
                require(
                    method["status"] == ("review" if enough else "abstain")
                    and len(links[name]) == (method["eligible"] if enough else 0),
                    "Abstention",
                )
        labels = recount(x, y, links)
        locale = locales[app]
        for name, actions in labels.items():
            by_locale[locale][name][app, view] = evaluate.measure(actions)
            for key in (
                f"{app}/{view}",
                f"{locale}/{view}",
                f"all/{view}",
                f"{locale}/pooled",
                "all/pooled",
            ):
                totals[key][name].extend(actions)
    require(
        not output["panels"]
        and all(
            len(times) == 84 and 0 < min(times) <= max(times) <= 10
            for times in timings.values()
        ),
        "Panel or timing",
    )
    results = {k: assess(data, trial.PRIMARY) for k, data in totals.items()}
    checks = {}
    for locale, variants in by_locale.items():
        loss = {m: r["loss"] for m, r in results[locale + "/pooled"]["methods"].items()}
        checks[locale] = {
            name: verdict(
                cells, [loss[name], *(v for k, v in loss.items() if k != name)]
            )
            for name, cells in variants.items()
        }
    return {
        "plan": digest(trial.PLAN),
        "seal": digest(trial.SEAL),
        "index": cost,
        "primary": trial.PRIMARY,
        "promotion": False,
        "panels": 84,
        "verdicts": checks,
        "cells": results,
        "selector_seconds": {
            name: {"median": median(t), "total": sum(t), "max": max(t)}
            for name, t in timings.items()
        },
    }


if __name__ == "__main__":
    with trial.build.study():
        print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
