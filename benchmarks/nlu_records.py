"""Reconcile multi-label case counts before adding joint diagnostic records."""

import json

from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Budget, Decisions, Experiment, Scope, seal

PLAN = HERE / "nlu-review-plan.json"
BASE = HERE / "nlu-vectors-plan.json"
SOURCE = HERE / "results/nlu-review.json"
FIELDS = (
    "n",
    "supported",
    "proposed",
    "exact",
    "wrong",
    "miss",
    "withheld",
    "false_on_empty",
    "partial",
    "subset",
    "spurious_only",
)


def check_counts(row):
    require(all(type(row[k]) is int and row[k] >= 0 for k in FIELDS), "Counts")
    n, known, attempts, good, bad, miss, held, outside, partial, subset, extra = (
        row[k] for k in FIELDS
    )
    require(
        n == attempts + miss + held
        and attempts == good + bad
        and known == attempts - outside + miss
        and subset + extra <= partial <= bad - outside
        and row["precision"] == (good / attempts if attempts else None)
        and row["coverage"] == (attempts / n if n else None)
        and row["loss"] == {str(p): p * bad + miss for p in (1, 10, 50)}
        and row["eligible"]
        is (
            attempts > 0
            and 100 * good >= 98 * attempts
            and 10 * attempts >= 3 * n
            and row["loss"]["10"] < known
        ),
        "Invalid ballot totals",
    )


def entries(report):
    plan = json.loads(PLAN.read_bytes())
    base = json.loads(BASE.read_bytes())
    primary = plan["primary"]
    sizes = base["sizes"]
    require(
        report["plan"] == digest(PLAN)
        and report["build"] == plan["build"] == digest(BASE)
        and base["protocol"] == LOCK
        and base["delivery"] == digest(HERE / "results/delivery-rankbound.json")
        and all(
            digest(HERE / k) == v
            for config in (base, plan)
            for k, v in config["helpers"].items()
        )
        and report["primary"] == primary
        and report["promotion"] is False
        and set(report["results"]) == set(sizes) | {"pooled"},
        "Provenance",
    )
    singles = {
        k + "." + m for k in plan["arms"] for m in ("nearest", "unanimous", "majority")
    }
    methods = (
        singles
        | {
            k + "." + m
            for k in plan["teams"]
            for m in ("nearest", "unanimous", "majority", "agreement")
        }
        | {primary.split(".")[0] + ".quorum"}
    )
    for domain, n in {**sizes, "pooled": sum(sizes.values())}.items():
        block = report["results"][domain]
        sections = block["views"]
        all_scores = sections["all"]
        require(
            set(sections) == {"all", "multiple", "single", "empty"}
            and all(set(sub) == methods for sub in sections.values()),
            "Methods",
        )
        for arm, r in all_scores.items():
            for view in sections.values():
                check_counts(view[arm])
            require(
                r["n"] == n
                and sections["empty"][arm]["supported"] == 0
                and all(
                    sections[k][arm]["n"] == sections[k][arm]["supported"]
                    for k in ("single", "multiple")
                )
                and all(
                    r[k]
                    == sum(sections[v][arm][k] for v in ("single", "multiple", "empty"))
                    for k in FIELDS
                ),
                "Subgroups",
            )
            if domain == "pooled":
                require(
                    all(
                        r[k]
                        == sum(
                            report["results"][d]["views"]["all"][arm][k] for d in sizes
                        )
                        for k in FIELDS
                    ),
                    "Pooled",
                )
        for arm, comparison in block["paired"].items():
            changes = comparison["changes"]
            require(
                all(
                    type(v) is int and v >= 0 and len(k.split("-")) == 2
                    for k, v in changes.items()
                )
                and sum(changes.values()) == n,
                "Transition count",
            )
            for pos, method in enumerate((arm, primary)):
                for state in ("exact", "wrong", "miss", "withheld"):
                    require(
                        all_scores[method][state]
                        == sum(
                            v for k, v in changes.items() if k.split("-")[pos] == state
                        ),
                        "Transition marginal",
                    )
            ci = comparison["per_query_95"]
            require(
                comparison["saving"]
                == all_scores[arm]["loss"]["10"] - all_scores[primary]["loss"]["10"]
                and comparison["positive"] is bool(ci and ci[0] > 0),
                "Contrast",
            )
        require(
            block["passed"]
            is (
                all_scores[primary]["eligible"]
                and all(block["paired"][arm]["positive"] for arm in singles)
            ),
            "Criterion",
        )
    require(
        report["passed"] is all(report["results"][k]["passed"] for k in sizes),
        "Overall",
    )
    for domain, n in sizes.items():
        for arm, row in report["results"][domain]["views"]["all"].items():
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(base["files"]),
                    partition=seal([base["revision"], base["split"], domain]),
                    origin="nlupp",
                    split="diagnostic",
                    capability="embed",
                    language="en",
                    domain="multi-intent-" + domain,
                    difficulty="4",
                    risk="standard",
                    hardware=base["hardware"],
                    channel="reference" if arm.startswith("bm25.") else "joint",
                    universe=n,
                    eligible=n,
                    budget=Budget(
                        seconds=60,
                        mib=3500,
                        threads=1,
                        steps=1,
                        case_seconds=base["seconds"]
                        + plan["seconds"]
                        + plan["score_seconds"],
                    ),
                ),
                engine=base["engine"],
                evaluator=plan["helpers"]["nlu_score.py"],
                evidence=digest(SOURCE),
                preregistration=digest(PLAN),
                configuration="nlupp." + arm.replace("+", "-"),
                configuration_sha256=seal([plan, arm]),
                metric="intent_set_loss_10",
                score=row["loss"]["10"] / n,
                direction="min",
                cases=n,
                decisions=Decisions(
                    accepted=row["proposed"], correct=row["exact"], failures=0
                ),
            )


def records():
    yield from entries(json.loads(SOURCE.read_bytes()))
