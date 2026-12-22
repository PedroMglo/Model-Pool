"""Descriptive link-level audit on sealed predictions. No further tuning."""

import json
from pathlib import Path

import assignment_trial as trial
import cascade_effect as effect
from alert_cost import frontier
from check import HERE, LOCK, digest, require
from paired import interval

from model_pool_mcp.qualification import seal


def observations(name, rows, track, report, files):
    outputs = {}
    hashes = {}
    for arm in trial.ARMS:
        blocks = []
        for kind, index, a, b in trial.groups(rows):
            if kind != track:
                continue
            path = trial.WORK / f"{name}-{track}-{index}-{arm}.json"
            hashes[path.name] = files[path.name]
            blocks.append((a, b, effect.read(path)))
        hits, errors = effect.links(blocks)
        stats = report["methods"][arm]
        require(
            len(hits) == stats["correct"]
            and len(errors) == stats["false_links"]
            and sum(len(b) for _, b, _ in blocks) == stats["targets"],
            "Population",
        )
        outputs[arm] = (hits, errors)
    require(report["evidence"] == seal(hashes), "Evidence")
    return outputs


def stability(full, stress, rows):
    """Distinguish a vanished target from a different target being chosen."""
    kept = {
        key for track, _, _, b in trial.groups(rows) if track == "missing" for key in b
    }
    correct, _ = full
    recovered, wrong = stress
    replaced = {i for i, _ in wrong}
    require(
        recovered <= kept and all(j in kept for _, j in wrong), "Missing-target audit"
    )
    return {
        "available": len(kept),
        "missing": len(rows) - len(kept),
        "originally_correct_removed": len(correct - kept),
        "removed_then_wrong": len((correct - kept) & replaced),
        "originally_correct_available": len(correct & kept),
        "still_correct": len(correct & recovered),
        "available_then_wrong": len(correct & replaced & kept),
        "available_then_unmatched": len((correct & kept) - replaced - recovered),
        "other_new_correct": len(recovered - correct),
    }


def loss_intervals(methods):
    """Only sources with a real counterpart incur abstention cost."""
    costs = {}
    for arm, m in methods.items():
        require(not m["failed_rows"], "Cannot price failed batches as abstentions")
        skipped = m["targets"] - m["accepted"] + m["false_on_missing"]
        errors = m["accepted"] - m["correct"]
        require(skipped >= 0 and errors >= 0, "Cost population")
        costs[arm] = (skipped, errors)
    return {"abstentions_and_errors": costs, "minimum_loss_intervals": frontier(costs)}


def report():
    path = HERE / "results/assignment.json"
    data = effect.read(path)
    pin = effect.read(trial.PLAN)
    proof = effect.predictions(trial.WORK, trial.PLAN)
    audit, items = trial.inventory()
    require(
        pin == data["receipt"]
        and pin["sources"] == audit
        and data["seal"] == digest(trial.WORK / "seal"),
        "Trial identity",
    )
    contrasts = {}
    changes = {}
    for name, rows in items.items():
        by_track = {}
        for track, key in (("complete", "results"), ("missing", "stress")):
            table = data[key][name]
            outcomes = observations(name, rows, track, table, proof["files"])
            by_track[track] = outcomes
            contrasts.setdefault(track, {})[name] = {
                arm: effect.contrast(outcomes["assignment"], outcomes[arm])
                for arm in trial.ARMS
                if arm != "assignment"
            }
        changes[name] = {
            arm: stability(by_track["complete"][arm], by_track["missing"][arm], rows)
            for arm in trial.ARMS
        }
    comparisons, losses = {}, {}
    for track, key in (("complete", "results"), ("missing", "stress")):
        stats = data[key]
        summary = {}
        for arm in trial.ARMS:
            totals = {
                field: sum(r["methods"][arm][field] for r in stats.values())
                for field in (
                    "correct",
                    "accepted",
                    "targets",
                    "eligible",
                    "seconds",
                    "false_on_missing",
                    "failed_rows",
                )
            }
            n = totals["eligible"]
            hits = totals["correct"]
            count = totals["accepted"]
            totals.update(
                precision=hits / count if count else None,
                coverage=count / n,
                f1=2 * hits / (count + totals["targets"]),
                unique=sum(r["unique"][arm] for r in stats.values()),
                seconds_per_correct=totals["seconds"] / hits if hits else None,
            )
            if arm != "assignment":
                gains = [
                    (name, delta[arm]["gained"] - delta[arm]["lost"], len(items[name]))
                    for name, delta in contrasts[track].items()
                ]
                net = sum(g for _, g, _ in gains)
                seconds = (
                    sum(r["methods"]["assignment"]["seconds"] for r in stats.values())
                    - totals["seconds"]
                )
                totals["assignment_minus_arm"] = {
                    "net_correct": net,
                    "net_seconds": seconds,
                    "seconds_per_extra_hit": seconds / net if net > 0 else None,
                    "net_per_source_interval": interval(gains),
                }
            summary[arm] = totals
        comparisons[track] = summary
        losses[track] = {
            "pooled": loss_intervals(summary),
            "applications": {
                name: loss_intervals(r["methods"]) for name, r in stats.items()
            },
        }
    return {
        "protocol": LOCK,
        "source": digest(path),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "cascade_effect.py",
                "assignment_trial.py",
                "paired.py",
                "alert_cost.py",
            )
        },
        "scope": "Supplementary descriptive analysis only. Compare exact ordered links. Primary trial delta counts shared erroneous sources. Resample whole applications, never treat missing as another independent replication.",
        "summary": comparisons,
        "loss_definition": "Post hoc. One unit per abstention when a match exists, zero for abstention when absent, x per wrong link. Closed intervals for nonnegative x, null upper bound means infinity. Excludes compute cost and does not change policy.",
        "loss": losses,
        "against": contrasts,
        "stability": changes,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
