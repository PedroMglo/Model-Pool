"""Audit outcome-conditioned replays, keeping previews out of inference counts."""

import json
import re
from collections import Counter
from statistics import median

from additional_records import case_budget
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "intent-route-plan.json"
SOURCE = HERE / "results/route-intentroute.json"
BASELINE = HERE / "results/route-pagelimits.json"
LOCALES = {"en": "en-US", "pt": "pt-PT"}
CAP = "classify_intent"


def read(path):
    return json.loads(path.read_bytes())


def audit(plan, report, version):
    candidate = version == "intentroute"
    install = HERE / "results" / f"offline-{version}.json"
    expected = (
        {"started": 53, "server": 1, "worker": 50, "cli": 2}
        if candidate
        else {"started": 1, "server": 1}
    )
    require(
        plan["versions"][version] == digest(install)
        and report["wheel"] == read(install)["installation"]["candidate"]["wheel"]
        and report["plan"] == digest(PLAN)
        and report["events"] == expected
        and report["topic"] == 2
        and report["controls"] == (6 if candidate else 0)
        and report["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and set(report["rows"]) == set(LOCALES),
        "Intent receipt",
    )
    for lang, rows in report["rows"].items():
        cases = plan["population"][lang]
        require(
            len(cases)
            == len(plan["prompts"][lang])
            == len(rows)
            == len({r["index"] for r in rows})
            == 12
            and Counter(r["stratum"] for r in rows) == plan["strata"],
            "Intent coverage",
        )
        for case, row in zip(cases, rows, strict=True):
            require(
                case["index"] == row["index"] and case["stratum"] == row["stratum"],
                "Sample",
            )
            if not candidate:
                require(
                    (row["status"], row["steps"])
                    in (("clarify", []), ("preview", ["classify"]), ("preview", [CAP]))
                    and "costs" not in row,
                    "Baseline",
                )
                continue
            require(
                row["status"] == "preview"
                and row["steps"] == [CAP]
                and re.fullmatch("[a-f0-9]{64}", row["response"])
                and row["accepted"] is (row["stratum"] in {"correct", "error"})
                and row["correct"] is (row["stratum"] == "correct")
                and set(row["costs"]) == {"ask", "analyze"}
                and all(
                    0 < c["rss"] <= plan["policy"]["max_mib"] * 1024
                    and 0 < c["seconds"] <= plan["policy"]["max_seconds"]
                    for c in row["costs"].values()
                ),
                "Decision replay",
            )


def records():
    plan = read(PLAN)
    original = read(HERE / "massive-plan.json")
    require(
        plan["protocol"] == LOCK
        and plan["source"] == digest(HERE / "results/massive.json")
        and plan["massive_plan"] == digest(HERE / "massive-plan.json")
        and plan["dataset"] == original["sha256"]
        and plan["revision"] == original["models"]["nli-minilm"]
        and plan["strata"] == {"correct": 4, "error": 4, "abstain": 2, "outside": 2}
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items()),
        "Intent plan",
    )
    audit(plan, read(BASELINE), "pagelimits")
    data = read(SOURCE)
    audit(plan, data, "intentroute")
    for lang, rows in data["rows"].items():
        n = len(rows)
        for channel in ("ask", "analyze"):
            costs = [r["costs"][channel] for r in rows]
            elapsed = [r["seconds"] * 1000 for r in costs]
            accepted = sum(r["accepted"] for r in rows)
            correct = sum(r["correct"] for r in rows)
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=plan["dataset"],
                    partition=seal(plan["population"][lang]),
                    origin="massive",
                    split="diagnostic",
                    capability=CAP,
                    language=LOCALES[lang],
                    domain="commands",
                    difficulty="2-3",
                    risk="standard",
                    hardware=plan["hardware"],
                    budget=case_budget(plan["policy"], 60),
                    channel=channel,
                    universe=n,
                    eligible=n,
                ),
                engine=data["engine"],
                evaluator=plan["helpers"]["intent_route.py"],
                evidence=digest(SOURCE),
                configuration="nli-minilm",
                configuration_sha256=seal(
                    [data["wheel"], plan["revision"], plan["policy"], channel]
                ),
                metric="accepted_precision",
                direction="max",
                score=correct / accepted,
                cases=n,
                decisions=Decisions(
                    accepted=accepted,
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
                    p50_ms=median(elapsed),
                    p95_ms=max(elapsed),
                    total_ms=sum(elapsed),
                    max_rss_kib=max(c["rss"] for c in costs),
                ),
                preregistration=digest(PLAN),
            )
