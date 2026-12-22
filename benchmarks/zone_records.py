"""Reconcile both wheels without counting the newline stress as a new population."""

import json
from statistics import median

from additional_records import case_budget
from check import HERE, LOCK, digest, require
from zone_review import ARMS, PLAN, POLICY, PROMPTS, VERSIONS

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal


def records():
    pin = json.loads(PLAN.read_bytes())
    require(
        pin["protocol"] == LOCK
        and pin["policy"] == POLICY
        and pin["prompts"] == PROMPTS
        and len(pin["cases"]) == 11
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Zone plan",
    )
    for version in VERSIONS:
        path = HERE / "results" / f"zone-{version}.json"
        data = json.loads(path.read_bytes())
        install = json.loads(
            (HERE / "results" / f"offline-{version}.json").read_bytes()
        )["installation"]
        rows = data["cases"]
        n = len(rows)
        require(
            data["plan"] == digest(PLAN)
            and data["wheel"] == pin["wheels"][version] == install["candidate"]["wheel"]
            and data["events"] == ["server", "server", "started", "started"]
            and data["isolation"]
            == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
            and data["stderr_bytes"] > 0
            and data["cli"] == 4
            and data["preview"] == 4 * n
            and data["denials"] == 9 * n
            and [r["case"] for r in rows] == list(pin["cases"]),
            "Zone receipt",
        )
        for r in rows:
            require(
                set(r["jobs"]) == set(PROMPTS) | {"ending"}
                and 0 < r["peak"] <= POLICY["max_mib"] * 1024
                and all(
                    set(job["times"]) == set(ARMS)
                    and type(job["correct"]) is bool
                    and len(job["response"]) == 64
                    for job in r["jobs"].values()
                ),
                "Zone jobs",
            )
            times = [t for j in r["jobs"].values() for t in j["times"].values()]
            require(
                0 < min(times) <= max(times) < POLICY["max_seconds"]
                and sum(times) <= r["elapsed"] < pin["case_seconds"],
                "Zone limits",
            )
        for job in (*PROMPTS, "ending"):
            diagnostic = job == "ending"
            cap = "compare" if diagnostic else job
            correct = sum(r["jobs"][job]["correct"] for r in rows)
            for arm in ARMS:
                costs = [1000 * r["jobs"][job]["times"][arm] for r in rows]
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=seal(pin["files"]),
                        partition=seal([pin["cases"], job]),
                        origin="tzdata",
                        split="diagnostic" if diagnostic else "evaluation",
                        capability=cap,
                        language="und" if arm == "analyze" else arm,
                        domain="table_migration",
                        difficulty="1",
                        risk="standard",
                        hardware=pin["hardware"],
                        budget=case_budget(POLICY, pin["case_seconds"]),
                        channel="analyze" if arm == "analyze" else "ask",
                        universe=n,
                        eligible=n,
                    ),
                    engine=data["engine"],
                    evaluator=pin["helpers"]["zone_review.py"],
                    evidence=digest(path),
                    configuration="native",
                    configuration_sha256=seal([data["wheel"], cap, arm, POLICY]),
                    metric="exact_result",
                    direction="max",
                    score=correct / n,
                    cases=n,
                    decisions=Decisions(
                        accepted=n,
                        correct=correct,
                        unambiguous=n,
                        selected_correctly=n,
                        traced=n,
                        failures=0,
                        forbidden_operations=0,
                        deterministic_model_calls=0,
                        exact_generation=0,
                        downloads=0,
                        leaks=0,
                        empty_successes=0,
                        budget_violations=0,
                    ),
                    resources=Resources(
                        p50_ms=median(costs),
                        p95_ms=sorted(costs)[(95 * n - 1) // 100],
                        total_ms=sum(costs),
                        max_rss_kib=max(r["peak"] for r in rows),
                    ),
                    preregistration=digest(PLAN),
                )
