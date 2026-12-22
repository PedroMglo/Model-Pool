"""Count claim checks only after validating their direction and comparison."""

import json
import re
from statistics import median

from additional_records import case_budget
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "claim-scope-plan.json"
SOURCE = HERE / "results/claim-claimscope.json"
BASELINE = HERE / "results/claim-intentroute.json"
LOCALES = {"en": "en", "pt": "pt-PT"}
CAP = "verify_claim"


def read(path):
    return json.loads(path.read_bytes())


def audit(plan, report, version):
    candidate = version == "claimscope"
    install = HERE / "results" / f"offline-{version}.json"
    expected = (
        {"started": 53, "worker": 50, "cli": 2, "server": 1}
        if candidate
        else {"started": 25, "worker": 24, "server": 1}
    )
    require(
        plan["versions"][version] == digest(install)
        and report["wheel"] == read(install)["installation"]["candidate"]["wheel"]
        and report["plan"] == digest(PLAN)
        and report["events"] == expected
        and report["controls"] == (12 if candidate else 0)
        and report["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and set(report["rows"]) == set(LOCALES),
        "Claim receipt",
    )
    for lang, rows in report["rows"].items():
        cases = plan["population"][lang]
        require(
            len(cases) == len(rows) == len({r["key"] for r in rows}) == 12, "Inventory"
        )
        for j, (case, row) in enumerate(zip(cases, rows, strict=True)):
            require(
                row["key"] == case["key"]
                and case["first"] == ("claim", "evidence")[(j + j // 2) % 2]
                and case["target"] == ("entailment", "contradiction")[j % 2]
                and row["bound"] is (candidate or case["first"] == "claim")
                and re.fullmatch("[a-f0-9]{64}", row["response"])
                and set(row["costs"]) == ({"ask", "analyze"} if candidate else {"ask"})
                and all(
                    0 < c["rss"] <= plan["policy"]["max_mib"] * 1024
                    and 0 < c["seconds"] <= plan["policy"]["max_seconds"]
                    for c in row["costs"].values()
                ),
                "Operand binding",
            )
            if candidate:
                require(
                    row["relation"] in ("neutral", "contradiction", "entailment")
                    and row["accepted"] is (row["relation"] != "neutral")
                    and row["correct"] is (row["relation"] == case["target"]),
                    "Verdict",
                )


def records():
    plan = read(PLAN)
    original = HERE / "manual-plan.json"
    require(
        plan["protocol"] == LOCK
        and plan["manual"] == digest(original)
        and plan["dataset"] == read(original)["source"]
        and plan["revision"] == read(HERE / "massive-plan.json")["models"]["nli-minilm"]
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items()),
        "Claim plan",
    )
    previous = read(BASELINE)
    audit(plan, previous, "intentroute")
    data = read(SOURCE)
    audit(plan, data, "claimscope")
    for lang, rows in data["rows"].items():
        require(
            all(
                (before["response"] == after["response"]) is before["bound"]
                for before, after in zip(previous["rows"][lang], rows, strict=True)
            ),
            "Unchanged direct order",
        )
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
                    origin="speex-manual",
                    split="diagnostic",
                    capability=CAP,
                    language=LOCALES[lang],
                    domain="manual",
                    difficulty="2-3",
                    risk="standard",
                    hardware=plan["hardware"],
                    budget=case_budget(plan["policy"], 60),
                    channel=channel,
                    universe=n,
                    eligible=n,
                ),
                engine=data["engine"],
                evaluator=plan["helpers"]["claim_scope.py"],
                evidence=digest(SOURCE),
                configuration="nli-minilm",
                configuration_sha256=seal(
                    [data["wheel"], plan["revision"], plan["policy"], channel]
                ),
                metric="accepted_precision",
                direction="max",
                score=correct / accepted if accepted else None,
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
