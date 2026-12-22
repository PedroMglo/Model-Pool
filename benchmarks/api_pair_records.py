"""Audit language routing separately from retrieval quality on the same snippets."""

from additional_records import api_search, case_budget, read
from api_search import compare
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "api-pair-plan.json"
REPORT = HERE / "results/api-pair.json"
BASELINE = HERE / "results/api-search.json"
PLAN_SHA = "3f86f500f7bd83b2b6f43480435e2bf2a3df4f7ca02ae3f7c2996bcc06fbe1a9"
REPORT_SHA = "0a1369928144bfe2daf8fa95a75104d9c29729d76cea7dd09a411f02d2106ffb"


def audit(report, pin, baseline):
    arms = report["arms"]
    require(
        report["promotion"] is False
        and set(arms) == set(pin["prompts"]) == {"pt", "en"}
        and report["parity"]
        is (arms["pt"]["ordered_results"] == arms["en"]["ordered_results"]),
        "Bilingual scope",
    )
    ref = baseline["measurements"]
    base = pin["base"]
    require(
        base["partition"] == baseline["receipt"]["partition"]
        and base["protocol"] == LOCK
        and len(ref) == 32,
        "Partition",
    )
    for lang, data in arms.items():
        events = data["events"]
        require(
            set(events) == {"server", "started", "worker"}
            and events["server"] == 1
            and events["started"] == events["worker"] + 1
            and events["worker"] >= 32 * 3 + 8,
            "Observer",
        )
        require(
            set(data["resources"])
            == set(pin["prompts"][lang])
            == set(baseline["resources"])
            and 0 < data["max_case"] < base["case_seconds"],
            "Missing operation or deadline",
        )
        rows = data["measurements"]
        require(len(rows) == len(ref), "Population")
        for r, old in zip(rows, ref, strict=True):
            answers = r["answers"]
            require(
                r["package"] == old["package"]
                and r["gold"] == old["gold"]
                and type(r["gold"]) is int
                and set(answers) == set(old["answers"])
                and all(
                    v is None or (type(v) is int and 0 <= v < 16)
                    for v in answers.values()
                )
                and answers["agreement"]
                == (
                    answers["rerank"]
                    if answers["embed_code"] == answers["rerank"]
                    else None
                )
                and all(
                    type(r[k]) is bool for k in ("classified", "exact", "class_answer")
                )
                and (not r["classified"] or r["class_answer"]),
                "Case identity or answer",
            )
        require(
            data["pooled"] == compare(rows)
            and data["packages"]
            == {
                k: compare([r for r in rows if r["package"] == k]) for k in base["pool"]
            },
            "Recount",
        )
        for cap, t in data["resources"].items():
            n = baseline["resources"][cap]["calls"]
            require(
                t["calls"] == n
                and t["controls"] == base["blocks"]
                and 0 < t["peak"] <= base["policy"]["max_mib"] * 1024
                and 0 < t["p50"] <= t["p95"] <= t["max"] < base["policy"]["max_seconds"]
                and t["max"] <= data["max_case"]
                and t["max"] <= t["seconds"] <= n * t["max"],
                "Cost or coverage",
            )


def records():
    pin, report = read(PLAN), read(REPORT)
    base = pin["base"]
    require(
        digest(PLAN) == report["plan"] == PLAN_SHA
        and digest(REPORT) == REPORT_SHA
        and digest(BASELINE) == pin["prior"]
        and all(
            digest(HERE / k) == v
            for hashes in (base["helpers"], pin["helpers"])
            for k, v in hashes.items()
        ),
        "Provenance",
    )
    prior = {r.scope.capability: r for r in api_search()}
    audit(report, pin, read(BASELINE))
    for lang, data in report["arms"].items():
        pooled = data["pooled"]
        for cap, t in data["resources"].items():
            n = t["calls"]
            literal = cap == "literal"
            hits = {
                "literal": pooled["exact"],
                "classify": pooled["classified"],
                "embed": n,
                "embed_code": n,
            }.get(cap)
            if hits is None:
                hits = pooled["ranks"][cap]["first"]
            prompt = pin["prompts"][lang][cap]
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=base["dataset"],
                    partition=seal([base["partition"], lang, prompt]),
                    origin="python-api-search",
                    split="replay",
                    capability=cap,
                    language=lang,
                    domain="python-docstrings",
                    difficulty="2-3",
                    risk="standard",
                    hardware=base["hardware"],
                    channel="ask",
                    budget=case_budget(base["policy"], base["case_seconds"]),
                    universe=prior[cap].scope.universe,
                    eligible=n,
                ),
                engine=base["engine"],
                evaluator=pin["helpers"]["api_pair.py"],
                evidence=seal([REPORT_SHA, lang, cap, t["evidence"]]),
                preregistration=PLAN_SHA,
                configuration=cap,
                configuration_sha256=seal(
                    [pin["wheel"], cap, base["models"], base["policy"], prompt]
                ),
                metric=prior[cap].metric,
                direction="max",
                score=hits / n,
                cases=n,
                decisions=Decisions(
                    accepted=n if literal else 0,
                    correct=hits if literal else 0,
                    failures=0,
                    unambiguous=n,
                    selected_correctly=n,
                    traced=n,
                    forbidden_operations=0,
                    deterministic_model_calls=0,
                    exact_generation=0,
                    downloads=0,
                    leaks=0,
                    empty_successes=0,
                    budget_violations=0,
                ),
                resources=Resources(
                    total_ms=1000 * t["seconds"],
                    p50_ms=1000 * t["p50"],
                    p95_ms=1000 * t["p95"],
                    max_rss_kib=t["peak"],
                ),
            )
