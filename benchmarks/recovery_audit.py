"""Audit the sealed consumer decisions using a separate endpoint and loss calculation."""

import json
from collections import Counter, defaultdict
from itertools import combinations, permutations
from unittest.mock import Mock

import recovery_dev
import recovery_trial as task
from center_audit import contrast, outcome
from check import HERE, digest, require
from squad_context import read

from examples.centered_review import recover
from model_pool_mcp.qualification import seal


def small_matchings():
    """Enumerate both one-to-one partial matchings, including unbalanced lists."""
    count = 0
    for h, w in ((2, 3), (3, 2), (3, 3)):
        links = [
            tuple(zip(rows, cols, strict=True))
            for size in range(min(h, w) + 1)
            for rows in combinations(range(h), size)
            for cols in permutations(range(w), size)
        ]
        for base in links:
            for peer in links:
                for gap in (0.449, 0.45):
                    use = 0 < len(base) < min(h, w)
                    callback = Mock(return_value=[(i, j, gap) for i, j in peer])
                    result = recover((h, w), base, callback)
                    expected = list(base)
                    if use and gap >= 0.45:
                        expected.extend(
                            p
                            for p in peer
                            if all(i != p[0] and j != p[1] for i, j in base)
                        )
                    require(
                        sorted(expected) == result and callback.call_count == int(use),
                        "Endpoint or trigger",
                    )
                    count += 1
    return count


def regressions():
    def unwanted():
        raise AssertionError("Unexpected peer call")

    require(recover((2, 2), [], unwanted) == [], "Abstention")
    require(recover((3, 1), [(2, 0)], unwanted) == [(2, 0)], "Complete")
    fixed = [(0, 0)]
    require(
        recover(
            (5, 5),
            fixed,
            lambda: [(0, 1, 0.99), (1, 0, 0.99), (2, 2, 0.45), (3, 3, 0.449)],
        )
        == [(0, 0), (2, 2)],
        "Overlap or boundary",
    )
    require(recover((2, 3), fixed, list) == fixed, "Peer abstention")
    for bad in (
        [(1, 2, 0.5)],
        [(1, 1, float("nan"))],
        [(1, 1, 1.1)],
        [(True, 1, 0.8)],
        [(1, 0, 0.9), (1, 1, 0.8)],
        [(0, 1, 0.7), (1, 1, 0.7)],
    ):
        try:
            recover((2, 2), fixed, lambda bad=bad: bad)
        except ValueError:
            continue
        raise AssertionError("Invalid review accepted")
    require(
        metrics(["a", "b", "c", "d"], ["b", "a", "c", "f"], [[0, 1], [1, 2], [3, 0]])
        == Counter(
            sources=4,
            eligible=3,
            correct=1,
            wrong=2,
            absent_wrong=1,
            accepted=3,
            missed=1,
            loss=21,
        ),
        "Accounting",
    )


def metrics(x, y, links):
    positions = dict(zip(y, range(len(y)), strict=True))
    mapping = dict(links)
    require(
        len(mapping) == len(links) == len(set(mapping.values()))
        and all(
            type(v) is int and 0 <= v < len(col)
            for p in links
            for v, col in zip(p, (x, y), strict=True)
        ),
        "Link validity",
    )
    eligible = missed = wrong = absent = 0
    for i, key in enumerate(x):
        target = positions.get(key)
        eligible += target is not None
        if i not in mapping:
            missed += target is not None
        elif mapping[i] != target:
            wrong += 1
            absent += target is None
    return Counter(
        sources=len(x),
        eligible=eligible,
        correct=len(mapping) - wrong,
        wrong=wrong,
        absent_wrong=absent,
        accepted=len(mapping),
        missed=missed,
        loss=10 * wrong + missed,
    )


def verify_review(out, minimum):
    base, peer = out[task.BASE], out[task.PEER]
    anchors = {tuple(p) for p in base["links"]}
    need = 0 < len(anchors) < 80
    used = [base, peer] if need else [base]
    for method, cut in (("review", minimum), ("unfiltered", 0)):
        expected = anchors.copy()
        if need:
            for (i, j), margin in zip(peer["links"], peer["gaps"], strict=True):
                if margin >= cut and all(i != a and j != b for a, b in anchors):
                    expected.add((i, j))
        row = out[method]
        require(
            row["links"] == [list(p) for p in sorted(expected)]
            and row["parents"] == [p["trace"] for p in used]
            and all(row[k] == sum(p[k] for p in used) for k in ("steps", "loads"))
            and row["peak"] == max(p["peak"] for p in used)
            and sum(p["seconds"] for p in used) <= row["seconds"] <= 120
            and row["steps"] <= 36,
            "Review or charge",
        )


def report(count):
    return dict(count) | {
        "precision": count["correct"] / count["accepted"]
        if count["accepted"]
        else None,
        "coverage": count["accepted"] / count["sources"],
        "loss_per_source": count["loss"] / count["sources"],
    }


def decision(rows):
    candidate = rows["review"]
    best = min(c["loss"] for m, c in rows.items() if m != "review")
    quality = (
        candidate["accepted"] * 2 >= candidate["sources"]
        and candidate["correct"] * 100 >= candidate["accepted"] * 98
        and candidate["loss"] * 2 <= candidate["sources"]
    )
    return {
        "quality": quality,
        "best_controls": sorted(
            k for k, c in rows.items() if k != "review" and c["loss"] == best
        ),
        "loss_saved_vs_best": best - candidate["loss"],
        "passed": quality and candidate["new_wrong"] == 0 and candidate["loss"] < best,
    }


def audit():
    regressions()
    receipt = read(task.WORK / "seal")
    plan = read(task.PLAN)
    require(
        receipt["plan"] == digest(task.PLAN)
        and plan == task.pin()
        and recovery_dev.calibrate() == read(task.DEV),
        "Experiment drift",
    )
    _, texts, cases = task.inventory()
    files = [task.WORK / f"{i}.json" for i in range(len(cases))]
    require(receipt["files"] == [digest(f) for f in files], "Unsealed files")
    stats = defaultdict(lambda: defaultdict(Counter))
    check = Counter()
    for i, ((app, block, view, x, y), file) in enumerate(
        zip(cases, files, strict=True)
    ):
        data = read(file)
        require(
            data["case"] == seal(cases[i])
            and 0 < data["seconds"] <= plan["case_seconds"]
            and data["protocol"] == task.trial.VERSION
            and len(set(x) & set(y)) == plan["views"][view]
            and len(set(x)) == len(set(y)) == 80,
            "Case",
        )
        outputs = data["outputs"]
        require(
            set(outputs)
            == set(plan["arms"]) | {"review", "unfiltered", "defer", "lexical"}
            and not outputs["defer"]["links"],
            "Controls",
        )
        left, right = (
            [texts[app][k][s] for k in keys] for s, keys in enumerate((x, y))
        )
        require(
            task.bitext.lexical(left, right) == outputs["lexical"]["links"],
            "Lexical control",
        )
        workers = cli = 0
        for method in plan["arms"]:
            r = outputs[method]
            parity = 2 if not block and method in plan["parity"] else 0
            require(
                r["parity"] == parity
                and r["denials"] == 3
                and len(r["denied_steps"]) == 3
                and r["language"] == ("pt", "en")[block]
                and len(r["trace"]) == 64
                and bool(r["links"]) != bool(r.get("abstention"))
                and 0 < r["seconds"] <= 120
                and 0 < r["peak"] <= 3500 * 1024
                and r["loads"] in (2, 4)
                and r["steps"] == 1 + 5 * r["loads"] <= 36,
                "Direct audit",
            )
            check.update(
                ask=1, parity=parity, denials=3, abstentions=int(not r["links"])
            )
            workers += (1 + parity) * r["loads"]
            cli += parity // 2
        for ext in ("stderr", "events"):
            require(data[ext] == digest(file.with_suffix("." + ext)), "Observer digest")
        require(
            data["observed"]
            == task.trial.events(file.with_suffix(".events"), 1, cli, workers),
            "Observer",
        )
        check.update(workers=workers)
        verify_review(outputs, plan["minimum"])
        for method, r in outputs.items():
            count = metrics(x, y, r["links"])
            other = outcome(x, y, r["links"])
            require(
                [len(other[k]) for k in ("correct", "wrong", "missing", "omitted")]
                == [count[k] for k in ("correct", "wrong", "absent_wrong", "missed")],
                "Independent recount",
            )
            if method in ("review", "unfiltered"):
                delta = contrast(other, outcome(x, y, outputs[task.BASE]["links"]))
                require(delta["lost"] == delta["avoided"] == 0, "Lost anchors")
                count.update(
                    new_wrong=delta["introduced"],
                    new_correct=delta["gained"],
                    reviews=len(r["parents"]) - 1,
                )
            if "seconds" in r:
                count.update({k: r[k] for k in ("seconds", "steps", "loads")})
            for origin in (app, "all"):
                stats[origin, view][method].update(count)
    cells = {
        f"{app}/{view}": {
            "methods": {k: report(c) for k, c in rows.items()},
            "decision": decision(rows) if app != "all" else None,
        }
        for (app, view), rows in stats.items()
    }
    decisions = [v["decision"] for v in cells.values() if v["decision"]]
    require(len(decisions) == 6 and check["ask"] == 108, "Population")
    return {
        "plan": receipt["plan"],
        "seal": digest(task.WORK / "seal"),
        "audit": digest(HERE / "recovery_audit.py"),
        "recount": digest(HERE / "center_audit.py"),
        "observations": check,
        "synthetic_matchings": small_matchings(),
        "elapsed_seconds": receipt["seconds"],
        "cells": cells,
        "qualified": all(v["passed"] for v in decisions),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, allow_nan=False, indent=2))
