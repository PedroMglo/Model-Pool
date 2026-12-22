"""Audit PDF case coverage and resource constraints without reading document text."""

import json
import re
from statistics import median

from additional_records import case_budget
from check import HERE, LOCK, digest, require
from page_scope import ARMS, PLAN, POLICY, PROMPTS, SOURCES, VERSIONS

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal


def audit(data, pin, version):
    candidate = version in (VERSIONS[-1], "naturalview")
    expected = {
        (name, cap, p, arm)
        for name, doc in pin["files"].items()
        for cap in PROMPTS
        for p in ([int(k) for k in doc["anchors"]] if cap == "read_page" else [None])
        for arm in ARMS
    }
    rows = data["cases"]
    require(
        len(rows) == len(expected) == 48
        and {(r["doc"], r["cap"], r["page"], r["arm"]) for r in rows} == expected,
        "PDF coverage",
    )
    guards = data["guards"]
    require(
        set(guards) == {k for k, v in pin["files"].items() if v["pages"] > 30}
        and all(
            (
                v == ["clarify", 1]
                if candidate
                else v[0] == "abstain" and 1 <= v[1] < POLICY["max_steps"]
            )
            for v in guards.values()
        ),
        "PDF limit",
    )
    workers = 48 + 3 + 2 + sum(v[1] for v in guards.values())
    require(
        data["events"] == {"server": 2, "worker": workers, "started": workers + 2}
        and data["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and data["stderr_bytes"] > 0
        and data["preview"] == 12
        and data["cli"] == 6
        and data["denials"] == 27
        and data["bounded_zero"] == 3
        and data["scan_controls"] == 2,
        "PDF controls",
    )
    for row in rows:
        actual = row["actual"]
        require(
            type(row["correct"]) is bool
            and (not row["correct"] or row["page"] == actual)
            and (
                actual is None
                if row["page"] is None
                else type(actual) is int
                and 1 <= actual <= pin["files"][row["doc"]]["pages"]
            )
            and re.fullmatch("[0-9a-f]{64}", row["response"])
            and 0 < row["seconds"] < POLICY["max_seconds"]
            and 0 < row["rss"] <= POLICY["max_mib"] * 1024,
            "PDF result",
        )
    return rows


def records():
    pin = json.loads(PLAN.read_bytes())
    require(
        pin["protocol"] == LOCK
        and pin["policy"] == POLICY
        and pin["prompts"] == PROMPTS
        and pin["arms"] == list(ARMS)
        and set(pin["files"]) == set(SOURCES)
        and all(
            len(f["anchors"]) == 3
            and all(1 < int(p) <= f["pages"] for p in f["anchors"])
            for f in pin["files"].values()
        )
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "PDF plan",
    )
    for version in VERSIONS:
        path = HERE / "results" / f"page-{version}.json"
        data = json.loads(path.read_bytes())
        install = json.loads(
            (HERE / "results" / f"offline-{version}.json").read_bytes()
        )["installation"]
        require(
            data["plan"] == digest(PLAN)
            and data["wheel"]
            == pin["wheels"][version]
            == install["candidate"]["wheel"],
            "PDF receipt",
        )
        rows = audit(data, pin, version)
        yield from measurements(
            pin,
            data,
            path,
            rows,
            origin="pdf_manuals",
            plan_path=PLAN,
            split="evaluation" if version == VERSIONS[-1] else "diagnostic",
        )


def measurements(pin, data, path, rows, *, origin, plan_path, split):
    for cap in PROMPTS:
        for arm in ARMS:
            channel, lang = arm.split(".")
            group = [r for r in rows if r["cap"] == cap and r["arm"] == arm]
            n = len(group)
            correct = sum(r["correct"] for r in group)
            costs = [1000 * r["seconds"] for r in group]
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(pin["files"]),
                    partition=seal([cap, pin["files"]]),
                    origin=origin,
                    split=split,
                    capability=cap,
                    language=lang,
                    domain="document_addressing",
                    difficulty="1",
                    risk="standard",
                    hardware=pin["hardware"],
                    budget=case_budget(POLICY, 60),
                    channel=channel,
                    universe=n,
                    eligible=n,
                ),
                engine=data["engine"],
                evaluator=pin["helpers"].get(
                    "typography_trial.py", pin["helpers"]["page_scope.py"]
                ),
                evidence=digest(path),
                configuration="pdfium",
                configuration_sha256=seal([data["wheel"], cap, arm, POLICY]),
                metric="page_anchor" if cap == "read_page" else "exact_count",
                direction="max",
                score=correct / n,
                cases=n,
                decisions=Decisions(
                    accepted=n,
                    correct=correct,
                    unambiguous=n,
                    selected_correctly=sum(r["actual"] == r["page"] for r in group),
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
                    p95_ms=max(costs),
                    total_ms=sum(costs),
                    max_rss_kib=max(r["rss"] for r in group),
                ),
                preregistration=digest(plan_path),
            )
