"""Validate the public module inventory and distinguish lint parity from quality."""

from statistics import median

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "python-review-plan.json"
REPORT = RESULTS / "python-review.json"


def audit(plan, data):
    require(
        plan["protocol"] == LOCK
        and data["promotion"] is False
        and data["plan"] == digest(PLAN)
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and set(plan["origins"]) == set(data["groups"]) == {"h11", "pyyaml"},
        "Source drift",
    )
    seen = set()
    jobs = {
        "inventory": ["inspect_python"],
        "diagnostics": ["inspect_python", "inspect_code"],
    }
    for origin, items in data["groups"].items():
        hashes = [x["module"] for x in items]
        require(
            hashes == plan["origins"][origin]["modules"]
            and hashes
            and len(set(hashes)) == len(hashes)
            and not seen.intersection(hashes),
            "Population",
        )
        seen.update(hashes)
        for case in items:
            rows = case["rows"]
            require(
                len(rows) == 4
                and {(r["job"], r["language"]) for r in rows}
                == {(j, l) for j in jobs for l in ("pt", "en")}
                and 0
                < sum(r["seconds"] for r in rows)
                <= case["case_seconds"]
                <= plan["case_seconds"],
                "Missing or incomplete case",
            )
            for r in rows:
                require(
                    r["steps"] == jobs[r["job"]]
                    and len(r["steps"]) <= plan["policy"]["max_steps"]
                    and 0 < r["seconds"] <= plan["policy"]["max_seconds"]
                    and 0 < r["peak_kib"] <= 1024 * plan["policy"]["max_mib"]
                    and all(
                        type(r[k]) is bool
                        for k in ("accepted", "inventory_match", "diagnostics_match")
                    ),
                    "Unexpected execution",
                )
    require(
        data["events"]
        == {"started": 6 * len(seen) + 1, "server": 1, "worker": 6 * len(seen)},
        "Observer drift",
    )


def records():
    require(
        digest(PLAN)
        == "4be7d026fa17808b1596f8441184ff70c0cf906b44bb2d64fbe3fde78d741f9a"
        and digest(REPORT)
        == "81180ebeea870fef732d1e926142af7987377b177a1ab3c6b05fc84134258c37",
        "Receipt drift",
    )
    plan, data = read(PLAN), read(REPORT)
    audit(plan, data)
    for origin, items in data["groups"].items():
        for job, prompts in plan["prompts"].items():
            for language, prompt in prompts.items():
                rows = [
                    r
                    for c in items
                    for r in c["rows"]
                    if (r["job"], r["language"]) == (job, language)
                ]
                times = sorted(r["seconds"] * 1000 for r in rows)
                n = len(rows)
                accepted = sum(r["accepted"] for r in rows)
                correct = sum(
                    r["accepted"] and r["inventory_match"] and r["diagnostics_match"]
                    for r in rows
                )
                combo = job == "diagnostics"
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=seal(plan["origins"][origin]),
                        partition=seal([origin, job, [c["module"] for c in items]]),
                        origin=origin,
                        split="evaluation",
                        capability="inspect_python",
                        language=language,
                        domain="python_modules",
                        difficulty="2" if combo else "1",
                        risk="standard",
                        hardware=plan["hardware"],
                        budget=case_budget(plan["policy"], plan["case_seconds"]),
                        channel="ask",
                        universe=n,
                        eligible=n,
                    ),
                    engine=plan["engine"],
                    evaluator=plan["helpers"]["python_review.py"],
                    evidence=seal([digest(REPORT), origin, job, language]),
                    configuration="ast-ruff" if combo else "ast",
                    configuration_sha256=seal(
                        [
                            plan["wheel"],
                            plan["ruff"] if combo else None,
                            prompt,
                            plan["policy"],
                        ]
                    ),
                    metric="inventory_and_lint_parity" if combo else "exact_inventory",
                    direction="max",
                    score=correct / n,
                    cases=n,
                    decisions=Decisions(
                        accepted=accepted,
                        correct=correct,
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
                        p50_ms=median(times),
                        p95_ms=times[(95 * n - 1) // 100],
                        total_ms=sum(times),
                        max_rss_kib=max(r["peak_kib"] for r in rows),
                    ),
                    preregistration=digest(PLAN),
                )
