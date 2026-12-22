"""Audit exact link overlap and conditional costs from both sealed predictions."""

import json
import time
from collections import Counter
from pathlib import Path

import cascade_controls as ctrl
import cascade_trial as main
from check import HERE, LOCK, digest, require
from paired import interval, paired


def read(path):
    return json.loads(path.read_text())


def predictions(work, plan):
    receipt = read(work / "seal")
    require(receipt["plan"] == digest(plan), "Prediction plan drift")
    require(
        all(digest(work / name) == sha for name, sha in receipt["files"].items()),
        "Prediction drift",
    )
    return receipt


def links(rows):
    correct, false = set(), set()
    for a, b, out in rows:
        for i, j in out["links"]:
            if a[i] == b[j]:
                correct.add(a[i])
            else:
                false.add((a[i], b[j]))
    return correct, false


def contrast(candidate, other):
    hits, wrong = candidate
    control, errors = other
    missed = {i for i, _ in errors}
    mistaken = {i for i, _ in wrong}
    require(not (missed & control or mistaken & hits), "Multiple links per source")
    return {
        "gained": len(hits - control),
        "lost": len(control - hits),
        "wrong_to_correct": len(hits & missed),
        "unmatched_to_correct": len(hits - control - missed),
        "correct_to_wrong": len(control & mistaken),
        "correct_to_unmatched": len(control - hits - mistaken),
        "unmatched_to_wrong": len(mistaken - control - missed),
        "wrong_to_unmatched": len(missed - hits - mistaken),
        "introduced": len(wrong - errors),
        "avoided": len(errors - wrong),
        "shared_wrong_links": len(wrong & errors),
        "shared_wrong_sources": len(mistaken & missed),
    }


def examples(rows, observations):
    """First witness of each direction in fixed input order. No source strings."""
    examples = {}
    errors = {arm: dict(wrong) for arm, (_, wrong) in observations.items()}
    for batch, a, b in main.base.groups(rows):
        indexes = {key: i for i, key in enumerate(b)}
        for i, key in enumerate(a):
            for single in (ctrl.FIRST, ctrl.OTHER, "exclude_peer", "exclude_primary"):
                for old, new in ((single, "cascade"), ("cascade", single)):
                    label = f"{old}_to_{new}"
                    if (
                        label in examples
                        or key not in errors[old]
                        or key not in observations[new][0]
                    ):
                        continue
                    examples[label] = {
                        "batch": batch,
                        "source_index": i,
                        "wrong_target_index": indexes[errors[old][key]],
                        "correct_target_index": indexes[key],
                    }
    return examples


def compare(totals, arm):
    gains = {}
    for name, row in totals.items():
        pair = row["against"][arm]
        gains[name] = pair["gained"] - pair["lost"]
    cost = sum(
        v["stats"]["cascade"]["seconds"] - v["stats"][arm]["seconds"]
        for v in totals.values()
    )
    gain = sum(gains.values())
    return {
        "net_correct": gain,
        "net_seconds": cost,
        "extra_seconds_per_net_correct": cost / gain if gain > 0 else None,
        "net_per_eligible_interval": interval(
            [(key, value, totals[key]["eligible"]) for key, value in gains.items()]
        ),
        "macro_f1": paired(
            [
                (key, v["stats"][arm]["f1"], v["stats"]["cascade"]["f1"])
                for key, v in totals.items()
            ]
        ),
    }


def report():
    started = time.monotonic()
    require(ctrl.pin() == read(ctrl.PLAN), "Inputs changed")
    source = HERE / "results/cascade.json"
    frozen = read(source)
    require(
        frozen["seal"] == digest(main.WORK / "seal")
        and frozen["receipt"] == read(main.PLAN),
        "Original drift",
    )
    receipts = {
        main.WORK: predictions(main.WORK, main.PLAN),
        ctrl.WORK: predictions(ctrl.WORK, ctrl.PLAN),
    }
    consumed = {folder: set() for folder in receipts}
    _, items = main.inventory()
    groups = {}
    controls = 0
    longest = 0
    for name, rows in items.items():
        observations = {}
        stats = {}
        costs = Counter()
        reasons = {}
        for arm in [*main.ARMS, *ctrl.ARMS]:
            track = ctrl.WORK if arm in ctrl.ARMS else main.WORK
            records = []
            for idx, a, b in main.base.groups(rows):
                file = f"{name}-{idx}-{arm}.json"
                require(file in receipts[track]["files"], "Unexpected prediction")
                consumed[track].add(file)
                r = read(track / file)
                records.append((a, b, r))
                costs[idx] += r["elapsed"]
            scores, _, _ = main.summary(records, False)
            if arm in main.ARMS:
                old = frozen["results"][name]["methods"][arm]
                require(all(old[k] == v for k, v in scores.items()), "Original score")
            else:
                controls += len(records)
                reasons[arm] = dict(Counter(r["reason"] for _, _, r in records))
            observations[arm] = links(records)
            stats[arm] = {
                k: scores[k]
                for k in (
                    "accepted",
                    "correct",
                    "precision",
                    "coverage",
                    "f1",
                    "seconds",
                    "failed_rows",
                    "p50",
                    "p95",
                    "ms_per_correct",
                )
            }
        longest = max(longest, *costs.values())
        same = (
            observations["budget"]
            == observations["exclude_peer"]
            == observations["absent_peer"]
        )
        full = observations["cascade"]
        ordinary = [observations[k] for k in main.prior.ENCODERS]
        ablated = [observations[k] for k in ("exclude_primary", "exclude_peer")]
        sets = [observations[k][0] for k in main.ARMS if k != "cascade"]
        groups[name] = {
            "eligible": len(rows),
            "stats": stats,
            "reasons": reasons,
            "same_first_stage": same,
            "first_corrections": examples(rows, observations),
            "against": {
                k: contrast(full, v) for k, v in observations.items() if k != "cascade"
            },
            "correct_beyond_individuals": len(
                full[0] - ordinary[0][0] - ordinary[1][0]
            ),
            "correct_beyond_ablations": len(full[0] - ablated[0][0] - ablated[1][0]),
            "correct_exclusive": len(full[0].difference(*sets)),
            "wrong_beyond_individuals": len(full[1] - ordinary[0][1] - ordinary[1][1]),
        }
    require(
        all(consumed[p] == set(receipts[p]["files"]) for p in receipts), "Unscored rows"
    )
    pooled = {k: compare(groups, k) for k in [*main.ARMS, *ctrl.ARMS] if k != "cascade"}
    elapsed = time.monotonic() - started
    # The published main bound includes all of its setup and scoring.
    maximum = (
        longest
        + receipts[ctrl.WORK]["overhead"]
        + elapsed
        + frozen["max_case"]
        - max(r["longest_batch"] for r in frozen["results"].values())
    )
    require(maximum < read(main.PLAN)["case_seconds"], "Case budget")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "paired": digest(HERE / "paired.py"),
        "controls": digest(ctrl.PLAN),
        "control_seal": digest(ctrl.WORK / "seal"),
        "source": digest(source),
        "controls_run": controls,
        "early_refusals": controls,
        "groups": groups,
        "pooled": pooled,
        "case_bound_seconds": maximum,
        "scope": "Robustness replay on the same applications. Shared false sources and identical false links distinguished. Exclusive means absent from all other main arms including lexical. Intervals resample whole applications. No new independent evaluation or profile promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
