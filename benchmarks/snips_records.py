"""Import joint review outcomes. Batch cost cannot establish per-request latency."""

import json

from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Budget, Decisions, Experiment, Scope, seal

PLAN = HERE / "snips-plan.json"
SOURCE = HERE / "results/snips.json"
ARMS = {"bm25", "e5", "mini", "pair", "adaptive"}


def counts(row, n, m):
    fields = (
        "correct",
        "wrong",
        "withheld_supported",
        "withheld_outside",
        "false_outside",
    )
    require(all(type(row[k]) is int and row[k] >= 0 for k in fields), "Counts")
    good = row["correct"]
    wrong = row["wrong"]
    false = row["false_outside"]
    proposals = good + wrong + false
    errors = wrong + false
    require(
        row["n"] == n + m
        and good + wrong + row["withheld_supported"] == n
        and false + row["withheld_outside"] == m
        and row["accepted"] == proposals
        and row["errors"] == errors
        and row["precision"] == (good / proposals if proposals else None)
        and row["coverage"] == proposals / (n + m)
        and row["loss"]
        == {str(w): w * errors + row["withheld_supported"] for w in (1, 10, 50)}
        and row["passes"]
        is (
            proposals > 0
            and 100 * good >= 98 * proposals
            and 10 * proposals >= 3 * (n + m)
            and row["loss"]["10"] < n
        ),
        "Inconsistent outcomes",
    )
    return Decisions(accepted=good + wrong, correct=good, failures=0)


def transitions(block):
    q = block["quality"]
    for a, b in (
        ("pair", "bm25"),
        ("pair", "e5"),
        ("pair", "mini"),
        ("adaptive", "pair"),
    ):
        row = block["paired"][a + "-" + b]
        delta = row["savings"]
        changes = row["transitions"]
        require(all(type(k) is int and k >= 0 for k in changes.values()), "Transitions")
        errors = {"wrong", "unsupported"}
        pairs = [(k.split("-"), v) for k, v in changes.items()]
        require(
            all(
                (left in {"unsupported", "outside"})
                == (right in {"unsupported", "outside"})
                for (left, right), _ in pairs
            ),
            "Mixed populations",
        )
        require(
            row["recovered"]
            == sum(
                v
                for (left, right), v in pairs
                if left != "correct" and right == "correct"
            )
            and row["lost"]
            == sum(
                v
                for (left, right), v in pairs
                if left == "correct" and right != "correct"
            )
            and row["introduced"]
            == sum(
                v
                for (left, right), v in pairs
                if left not in errors and right in errors
            )
            and row["shared_errors"]
            == sum(
                v for (left, right), v in pairs if left in errors and right in errors
            ),
            "Error attribution",
        )
        for i, label in enumerate((b, a)):
            for status, key in (
                ("correct", "correct"),
                ("wrong", "wrong"),
                ("unsupported", "false_outside"),
                ("miss", "withheld_supported"),
                ("outside", "withheld_outside"),
            ):
                require(
                    sum(v for k, v in changes.items() if k.split("-")[i] == status)
                    == q[label][key],
                    "Transition totals",
                )
        require(
            delta["n"] == block["cases"] == sum(changes.values())
            and delta["delta"]
            == (q[b]["loss"]["10"] - q[a]["loss"]["10"]) / block["cases"]
            and q[a]["correct"] - q[b]["correct"] == row["recovered"] - row["lost"]
            and q[a]["errors"] == row["introduced"] + row["shared_errors"],
            "Marginal gain",
        )


def entries(plan, report):
    require(
        plan["protocol"] == LOCK
        and plan["excluded_intent"] == "GetWeather"
        and report["plan"] == digest(PLAN)
        and report["promotion"] is False
        and plan["delivery"] == digest(HERE / "results/delivery-selectiontrace.json")
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and set(report["costs"]) == ARMS
        and set(report["views"]) == {"all", "disjoint"},
        "Provenance",
    )
    for arm, cost in report["costs"].items():
        n = cost["encoded_queries"]
        require(
            0 < cost["wall_seconds"] <= plan["arm_seconds"]
            and sum(cost["reasons"].values()) == 700
            and 0 <= n <= 700
            and cost["query_batches"] == (n + 15) // 16
            and (arm == "adaptive" or n == (0 if arm == "bm25" else 700))
            and cost["fusion_queries"] == (n if arm in ("pair", "adaptive") else 0),
            "Cost",
        )
        if n:
            model = dict(plan["arms"])[arm]
            stats = cost["embedding"]
            require(0 < stats["build_seconds"] <= cost["wall_seconds"], "Build time")
            for role, batches in (("passage", 113), ("query", cost["query_batches"])):
                r = stats["by_model"][model][role]
                require(
                    r["loads"] == batches
                    and r["all_calls"] == batches + 3 * min(2, batches)
                    and 0 < r["p50"] <= r["p95"] <= r["max"] <= 60
                    and 0 < r["peak_kib"] <= 3500 * 1024,
                    "Resource limits",
                )
    for name, block in report["views"].items():
        sizes = block["by_intent"]
        m = sizes.get(plan["excluded_intent"], 0)
        n = block["cases"] - m
        require(
            set(block["quality"]) == ARMS
            and 0 <= m <= 100
            and 0 < n <= 600
            and n + m == sum(sizes.values())
            and all(0 <= v <= 100 for v in sizes.values())
            and (name != "all" or (len(sizes) == 7 and n + m == 700)),
            "Population",
        )
        for arm, row in block["quality"].items():
            counts(row, n, m)
        transitions(block)
        q = block["quality"]
        primary = (
            q["pair"]["passes"]
            and (q["e5"]["passes"] or q["mini"]["passes"])
            and all(
                block["paired"]["pair-" + k]["savings"]["interval"][0] > 0
                for k in ("bm25", "e5", "mini")
            )
        )
        adaptive = (
            q["adaptive"]["passes"]
            and q["adaptive"]["errors"] <= q["pair"]["errors"]
            and q["adaptive"]["loss"]["10"] <= q["pair"]["loss"]["10"]
        )
        require(
            block["primary"] is primary and block["adaptive_quality"] is adaptive,
            "Decision",
        )
    costs = report["costs"]
    fewer = all(
        costs["adaptive"][k] < costs["pair"][k]
        for k in ("encoded_queries", "query_batches")
    )
    require(
        report["primary"] is all(v["primary"] for v in report["views"].values())
        and report["secondary"]
        is (fewer and all(v["adaptive_quality"] for v in report["views"].values())),
        "Overall decision",
    )
    # The disjoint check is a subset, never a second origin.
    for arm, row in report["views"]["all"]["quality"].items():
        d = counts(row, 600, 100)
        for metric, eligible, loss, decisions in (
            (
                "loss_per_source_10",
                600,
                10 * row["wrong"] + row["withheld_supported"],
                d,
            ),
            ("unsupported_false_rate", 100, row["false_outside"], None),
        ):
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(plan["files"]),
                    partition=seal([plan["revision"], plan["excluded_intent"], metric]),
                    origin="snips",
                    split="diagnostic",
                    capability="embed",
                    language="en",
                    domain="open-set",
                    difficulty="3",
                    risk="standard",
                    hardware=plan["hardware"],
                    channel="reference" if arm == "bm25" else "joint",
                    universe=700,
                    eligible=eligible,
                    budget=Budget(
                        seconds=60,
                        mib=3500,
                        threads=1,
                        steps=1,
                        case_seconds=plan["arm_seconds"],
                    ),
                ),
                engine=seal([plan["engines"], plan["delivery"]]),
                evaluator=plan["helpers"]["snips_score.py"],
                evidence=digest(SOURCE),
                preregistration=digest(PLAN),
                configuration="snips." + arm,
                configuration_sha256=seal([plan, arm]),
                metric=metric,
                score=loss / eligible,
                direction="min",
                cases=eligible,
                decisions=decisions,
            )


def records():
    yield from entries(json.loads(PLAN.read_text()), json.loads(SOURCE.read_text()))
