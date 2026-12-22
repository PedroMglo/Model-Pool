"""Reconcile aggregate bilingual routing and per-source decisions offline."""

from collections import Counter
from statistics import median

from additional_records import case_budget, read
from check import HERE, LOCK, digest, require
from choice_records import audit_conflicts, audit_method, compare_counts

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "audited-pairs-plan.json"
OUTPUT = HERE / "results/audited-pairs.json"
VERSION = "2025-11-25"
APPS = ("dpkg", "remmina", "rhythmbox")
VIEWS = {"complete": 80, "partial": 64}
ARMS = [
    "e5-small",
    "paraphrase-minilm",
    "consensus",
    "cascade",
    "assignment",
    "dual_cosine",
    "adaptive",
    "e5-small-centered",
    "paraphrase-minilm-centered",
]


def timing_summary(samples, correct):
    ms = [s["seconds"] * 1000 for s in samples]
    return {
        "p50_ms": median(ms),
        "p95_ms": max(ms),
        "total_ms": sum(ms),
        "ms_per_correct": sum(ms) / correct if correct else None,
        "peak_kib": max(s["peak"] for s in samples),
    }


def check_gates(metrics):
    losses = sorted(m["loss"] for m in metrics.values())
    result = {}
    for arm, m in metrics.items():
        failures = []
        if m["precision"] is None or m["precision"] < 0.98:
            failures.append("precision")
        if m["coverage"] < 0.5:
            failures.append("coverage")
        if m["loss"] / m["sources"] > 0.5:
            failures.append("loss")
        if m["loss"] >= losses[1]:
            failures.append("control")
        result[arm] = failures
    return result


def verify_sample(plan, arm, block, item):
    direct = arm in plan["models"] or arm.endswith("-centered")
    optional = arm in ("assignment", "cascade")
    loads = item["loads"]
    parity = 2 if block == 0 and arm in plan["parity"] else 0
    policy = plan["policy"]
    require(
        loads in ((2,) if direct else (2, 4) if optional else (4,))
        and item["steps"] == 5 * loads + 1 <= policy["max_steps"]
        and item["language"] == ("pt", "en")[block]
        and item["denied_steps"] == [6 if direct else 1, 0, 1]
        and item["denials"] == 3
        and item["parity"] == parity
        and 0 < item["seconds"] <= policy["max_seconds"]
        and 0 < item["peak"] <= policy["max_mib"] * 1024
        and len(item["trace"]) == 64
        and set(item["trace"]) <= set("0123456789abcdef"),
        "Call receipt",
    )
    return Counter(
        ask=1,
        preview=1,
        denials=3,
        parity=parity,
        charged_denials=sum(item["denied_steps"]),
        loads=loads,
        parity_loads=loads * parity,
        abstentions=int("abstention" in item),
    )


def audit_plan(plan, report):
    receipt = report["receipt"]
    require(
        plan["protocol"] == report["protocol"] == LOCK
        and receipt["plan"] == digest(PLAN)
        and report["transport"] == VERSION
        and report["promotion"] is False
        and report["scorer"] == digest(HERE / "audited_score.py")
        and set(report["helpers"])
        == {"choice_transfer_score.py", "reciprocal_score.py"}
        and all(
            digest(HERE / k) == v
            for k, v in (plan["programs"] | report["helpers"]).items()
        )
        and plan["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and plan["arms"] == ARMS
        and plan["views"] == VIEWS
        and set(plan["sources"]) == set(APPS)
        and set(report["results"]) == set(APPS) | {"pooled"}
        and len(set(receipt["files"]))
        == len(receipt["files"])
        == len(report["runs"])
        == 12
        and len({r["case"] for r in report["runs"]}) == 12,
        "Audit plan",
    )


def audit_groups(plan, report):
    methods = set(ARMS) | {"lexical"}
    counts = Counter()
    runs = {(r["app"], r["view"], r["block"]): r for r in report["runs"]}
    require(len(runs) == 12, "Duplicate case")
    for app in [*APPS, "pooled"]:
        views = report["results"][app]
        require(set(views) == set(VIEWS), "Missing view")
        for view, g in views.items():
            n = 6 if app == "pooled" else 2
            metrics = g["methods"]
            require(
                set(metrics) == methods
                and set(g["assignment_vs"]) == methods - {"assignment"}
                and set(g["costs"]) == set(g["efficiency"]) == set(ARMS)
                and g["gates"] == check_gates(metrics),
                "Controls",
            )
            audit_conflicts(g["conflicts"], metrics, 80 * n, VIEWS[view] * n)
            for name, m in metrics.items():
                audit_method(m, 80 * n, VIEWS[view] * n)
                if name != "assignment":
                    compare_counts(g["assignment_vs"][name], metrics["assignment"], m)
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
                                report["results"][a][view]["methods"][name][k]
                                for a in APPS
                            ),
                            "Pooled totals",
                        )
                if name == "lexical":
                    continue
                samples = g["costs"][name]
                require(
                    len(samples) == n
                    and g["efficiency"][name] == timing_summary(samples, m["correct"]),
                    "Latency summary",
                )
                active = sum("abstention" not in s for s in samples)
                require(
                    active * (48 if name.endswith("-centered") else 1)
                    <= m["accepted"]
                    <= 80 * active,
                    "Responses",
                )
                if app == "pooled":
                    require(
                        samples
                        == [
                            sample
                            for a in APPS
                            for sample in report["results"][a][view]["costs"][name]
                        ],
                        "Pooled costs",
                    )
            if app == "pooled":
                continue
            for block in (0, 1):
                run = runs[app, view, block]
                calls = Counter()
                for arm in ARMS:
                    calls.update(
                        verify_sample(plan, arm, block, g["costs"][arm][block])
                    )
                counts.update(calls)
                workers = calls["loads"] + calls["parity_loads"]
                cli = calls["parity"] // 2
                require(
                    0 < run["seconds"] <= plan["case_seconds"]
                    and run["observed"]
                    == {
                        "started": 1 + workers + cli,
                        "server": 1,
                        "worker": workers,
                        **({"cli": cli} if cli else {}),
                    },
                    "Mismatched processes",
                )
    require(
        dict(counts) == report["counts"]
        and counts["ask"] == 108
        and counts["denials"] == 324
        and counts["parity"] == 24,
        "Call totals",
    )


def records():
    pin = read(PLAN)
    data = read(OUTPUT)
    audit_plan(pin, data)
    audit_groups(pin, data)
    budget = case_budget(pin["policy"], pin["case_seconds"])
    for app, source in pin["sources"].items():
        for view, g in data["results"][app].items():
            for arm in [*ARMS, "lexical"]:
                m = g["methods"][arm]
                reference = arm == "lexical"
                timing = g["efficiency"].get(arm)
                calls = len(g["costs"].get(arm, []))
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
                        channel="reference" if reference else "ask",
                        budget=budget,
                        universe=source["universe"],
                        eligible=m["sources"],
                    ),
                    engine=pin["engine"],
                    evaluator=data["scorer"],
                    preregistration=digest(PLAN),
                    evidence=seal([data["receipt"], app, view, g]),
                    configuration=arm,
                    configuration_sha256=seal(["lexical", pin["programs"]["bitext.py"]])
                    if reference
                    else seal([pin["requests"][arm], pin["models"], pin["prompts"]]),
                    metric="loss_per_source_10",
                    direction="min",
                    score=m["loss"] / m["sources"],
                    cases=m["sources"],
                    decisions=Decisions(
                        accepted=m["accepted"], correct=m["correct"], failures=0
                    )
                    if reference
                    else Decisions(
                        accepted=m["accepted"],
                        correct=m["correct"],
                        failures=0,
                        unambiguous=calls,
                        selected_correctly=calls,
                        traced=m["sources"],
                        forbidden_operations=0,
                        deterministic_model_calls=0,
                        exact_generation=0,
                        downloads=0,
                        leaks=0,
                        empty_successes=0,
                        budget_violations=0,
                    ),
                    resources=None
                    if reference
                    else Resources(
                        p50_ms=timing["p50_ms"],
                        p95_ms=timing["p95_ms"],
                        total_ms=timing["total_ms"],
                        max_rss_kib=timing["peak_kib"],
                    ),
                )
