"""Reconcile prospective paired alignment evidence without private texts."""

from collections import Counter
from statistics import median

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "choice-transfer-plan.json"
RESULTS_FILE = RESULTS / "choice-transfer.json"


def audit_method(row, n, available):
    a = row["accepted"]
    correct = row["correct"]
    wrong = row["wrong"]
    absent = row["on_missing"]
    require(
        row["sources"] == n
        and row["available"] == available
        and 0 <= correct == a - wrong <= available
        and 0 <= absent <= min(n - available, wrong)
        and 0 <= row["skipped"] == available - a + absent
        and row["loss"] == wrong * 10 + row["skipped"]
        and row["precision"] == (correct / a if a else None)
        and row["coverage"] == a / n
        and row["f1"] == 2 * correct / (available + a),
        "Inconsistent outcomes",
    )
    return bool(50 * wrong <= a and 2 * a >= n and row["f1"] >= 0.8)


def compare_counts(comparison, choice, alternative):
    require(
        comparison["gained"] - comparison["lost"]
        == choice["correct"] - alternative["correct"]
        and comparison["introduced"] - comparison["avoided"]
        == choice["wrong"] - alternative["wrong"]
        and 0 <= comparison["gained"] <= choice["correct"]
        and 0 <= comparison["lost"] <= alternative["correct"]
        and 0 <= comparison["introduced"] <= choice["wrong"]
        and 0 <= comparison["avoided"] <= alternative["wrong"],
        "Invalid paired counts",
    )


def audit_conflicts(groups, methods, n, available):
    require(
        set(groups) <= {"agree", "disagree", "one", "neither"}
        and sum(g["cases"] for g in groups.values()) == n
        and sum(g["available"] for g in groups.values()) == available,
        "Conflict population",
    )
    for label, group in groups.items():
        require(
            group["both_wrong"]
            == (
                group["cases"] - group["either_correct"]
                if label in ("agree", "disagree")
                else 0
            ),
            "Shared errors",
        )
    for arm in ("cascade", "assignment", "adaptive", "consensus", "dual_cosine"):
        for g in groups.values():
            good = g[arm + ".correct"]
            require(
                good - g["either_correct"] == g[arm + ".new_correct"] - g[arm + ".lost"]
                and 0 <= g[arm + ".new_correct"] <= good <= g["available"] <= g["cases"]
                and 0 <= g[arm + ".lost"] <= g["either_correct"] <= g["available"]
                and 0 <= g[arm + ".wrong"] <= g["cases"] - good
                and 0 <= g[arm + ".withheld_available"] <= g["available"] - good,
                "Conflict outcomes",
            )
        for field, key in (
            ("correct", "correct"),
            ("wrong", "wrong"),
            ("withheld_available", "skipped"),
        ):
            require(
                sum(g[arm + "." + field] for g in groups.values()) == methods[arm][key],
                "Conflict margins",
            )


def records():
    pin = read(PLAN)
    data = read(RESULTS_FILE)
    receipt = data["receipt"]
    apps = pin["sources"]
    views = pin["views"]
    arms = pin["arms"]
    methods = [*arms, "lexical"]
    require(
        data["protocol"] == pin["protocol"] == LOCK
        and receipt["plan"] == digest(PLAN)
        and pin["adapter"] == digest(HERE / "choice_transfer.py")
        and data["scorer"] == digest(HERE / "choice_transfer_score.py")
        and all(digest(HERE / k) == v for k, v in pin["programs"].items())
        and pin["choice"]["choice"] == "assignment"
        and pin["choice"]["evaluation_choice"] == "cascade"
        and data["promotion"] is False
        and len(set(receipt["files"]))
        == len(receipt["files"])
        == len(data["case_seconds"])
        == 18
        and len(apps) == 3
        and len(set(arms)) == len(arms) == 9
        and set(data["results"]) == set(apps) | {"pooled"}
        and views == {"complete": 80, "missing": 64, "partial": 64}
        and 0
        < min(data["case_seconds"])
        <= max(data["case_seconds"])
        == data["max_elapsed"]
        <= pin["case_seconds"],
        "Transfer plan",
    )
    budget = case_budget(pin["policy"], pin["case_seconds"])
    counts = Counter()
    failed = {k: {app: [] for app in apps} for k in methods}
    for app in [*apps, "pooled"]:
        items = data["results"][app]
        require(set(items) == set(views), "Missing scenario")
        for view, size in views.items():
            group = items[view]
            metrics = group["methods"]
            blocks = 6 if app == "pooled" else 2
            audit_conflicts(group["conflicts"], metrics, blocks * 80, blocks * size)
            require(
                set(metrics) == set(methods)
                and set(group["costs"]) == set(arms)
                and set(group["assignment_vs"]) == set(methods) - {"assignment"},
                "Incomplete controls",
            )
            for arm, m in metrics.items():
                n = blocks * 80
                ok = audit_method(m, n, blocks * size)
                if arm != "assignment":
                    compare_counts(
                        group["assignment_vs"][arm], metrics["assignment"], m
                    )
                if app == "pooled":
                    for k in (
                        "accepted",
                        "correct",
                        "wrong",
                        "on_missing",
                        "skipped",
                        "loss",
                    ):
                        require(
                            m[k]
                            == sum(
                                data["results"][name][view]["methods"][arm][k]
                                for name in apps
                            ),
                            "Pooled totals",
                        )
                    continue
                if not ok:
                    failed[arm][app].append(view)
                if arm == "lexical":
                    continue
                samples = group["costs"][arm]
                parity = (
                    3 if arm in ("cascade", "assignment") and view != "partial" else 0
                )
                expected_loads = (
                    (2,)
                    if arm in pin["models"] or arm.endswith("-centered")
                    else (2, 4)
                    if arm in ("assignment", "cascade")
                    else (4,)
                )
                require(
                    len(samples) == 2
                    and [s["parity"] for s in samples] == [parity, 0]
                    and all(
                        s["denials"] == 2
                        and 0 < s["seconds"] <= budget.seconds
                        and 0 < s["peak"] <= budget.mib * 1024
                        and s["loads"] in expected_loads
                        and s["steps"]
                        == 1 + s["loads"] // 2 * (9 if view == "missing" else 10)
                        <= budget.steps
                        for s in samples
                    ),
                    "Measured costs",
                )
                withheld = sum("abstention" in s for s in samples)
                # Distractors may receive false links. The upper bound is the
                # number of candidates, not the number of true translations.
                candidates = 64 if view == "missing" else 80
                require(
                    (2 - withheld) * (48 if arm.endswith("-centered") else 1)
                    <= m["accepted"]
                    <= (2 - withheld) * candidates,
                    "Abstentions",
                )
                counts.update(
                    {
                        "analyze": 2,
                        "preview": 2,
                        "parity": parity,
                        "denials": 4,
                        "abstentions": withheld,
                    }
                )
                source = apps[app]
                times = [s["seconds"] * 1000 for s in samples]
                require(
                    group["efficiency"][arm]
                    == {
                        "p50_ms": median(times),
                        "p95_ms": max(times),
                        "peak_kib": max(s["peak"] for s in samples),
                        "total_ms": sum(times),
                        "ms_per_correct": sum(times) / m["correct"]
                        if m["correct"]
                        else None,
                    },
                    "Cost summary",
                )
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=source["dataset"],
                        partition=seal([source["partition"], pin["partition"], view]),
                        origin=app,
                        split="evaluation" if view == "complete" else "diagnostic",
                        capability="align",
                        language="en-pt",
                        domain="short_lines",
                        difficulty="2-3",
                        risk="standard",
                        hardware=pin["hardware"],
                        channel="analyze",
                        budget=budget,
                        universe=source["universe"],
                        eligible=n,
                    ),
                    engine=pin["engine"],
                    evaluator=data["scorer"],
                    preregistration=digest(PLAN),
                    evidence=seal([receipt["plan"], app, view, group]),
                    configuration=arm,
                    configuration_sha256=seal([pin["requests"][arm], pin["models"]]),
                    metric="link_f1",
                    direction="max",
                    score=m["f1"],
                    cases=n,
                    decisions=Decisions(
                        accepted=m["accepted"],
                        correct=m["correct"],
                        failures=0,
                        traced=n,
                        exact_generation=0,
                        budget_violations=0,
                        empty_successes=0,
                    ),
                    resources=Resources(
                        p50_ms=median(times),
                        p95_ms=max(times),
                        total_ms=sum(times),
                        max_rss_kib=max(s["peak"] for s in samples),
                    ),
                )
    require(
        dict(counts) == data["counts"]
        and failed == data["failed_views"]
        and data["pass_both"]
        == {
            k: sum(not set(v) & {"complete", "missing"} for v in group.values())
            for k, group in failed.items()
        },
        "Aggregate outcomes",
    )
