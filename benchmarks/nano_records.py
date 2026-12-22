"""Audit paired load savings and record only the five diagnostic retrieval arms."""

import math

from additional_records import RESULTS, read
from check import HERE, LOCK, digest, require
from gaming_records import audit_pairs, retrieval_records

PLAN = HERE / "nano-rank-plan.json"
BUILD = HERE / "nano-build-plan.json"
RESULT = RESULTS / "nanoquora.json"
PIN = "f6e215545289349cbbbe56eeda7997f5162c76219a0e7505db3433918654a5c0"


def audit_costs(data, pin, facts):
    stats, fusion = data["stats"], data["fusion"]
    require(
        0 < data["rank_seconds"] <= pin["max_seconds"]
        and 0 < stats["build_seconds"] <= 1200
        and stats["events"] == {"started": 861, "server": 5, "worker": 842, "cli": 14}
        and stats["first"]["loads"] == 5
        and stats["steady"]["loads"] == 795
        and set(stats["by_model"]) == set(facts["models"])
        and fusion["protocol"] == stats["protocol"]
        and fusion["calls"] == 100
        and fusion["controls"] == 12
        and fusion["events"] == {"started": 5, "server": 1, "cli": 4}
        and set(fusion["times"]) == {pin["primary"], pin["secondary"]}
        and all(
            t["loads"] == 0
            and 0
            < t["p50"]
            <= t["p95"]
            <= t["max"]
            <= t["seconds"]
            <= data["rank_seconds"]
            for t in fusion["times"].values()
        ),
        "Build or fusion",
    )
    models = stats["by_model"]
    for row in models.values():
        for key, loads, controls in (("single", 320, 12), ("grouped", 80, 9)):
            arm = row[key]
            roles = arm["by_role"]
            require(
                arm["loads"] == loads
                and arm["steps"] == 320
                and arm["controls"] == controls
                and set(roles) == {"query", "passage"}
                and roles["query"]["steps"] == 4
                and roles["passage"]["steps"] == 316
                and roles["query"]["loads"] == loads // 80
                and roles["passage"]["loads"] == 79 * (loads // 80)
                and sum(x["controls"] for x in roles.values()) == controls
                and math.isclose(
                    sum(x["seconds"] for x in roles.values()),
                    arm["seconds"],
                    rel_tol=1e-12,
                )
                and all(
                    0 < x["p50"] <= x["p95"] <= x["max"] <= 60
                    and x["max"] <= x["seconds"] <= 60 * x["loads"]
                    and 0 < x["peak_kib"] <= 1024 * facts["policy"]["max_mib"]
                    for x in (arm, *roles.values())
                ),
                "Batch costs",
            )
        require(
            0 <= row["faster_blocks"] <= 80
            and row["reduction"]
            == 1 - row["grouped"]["seconds"] / row["single"]["seconds"],
            "Reduction",
        )
    require(
        stats["cost_signal"] is all(r["reduction"] >= 0.20 for r in models.values()),
        "Cost signal",
    )


def records():
    pin, facts, data = read(PLAN), read(BUILD), read(RESULT)
    install = RESULTS / "offline-vectorbatch.json"
    require(
        data["plan"] == digest(PLAN) == PIN
        and pin["build"] == digest(BUILD)
        and facts["protocol"] == LOCK
        and facts["installation"] == digest(install)
        and facts["archive"] == read(install)["installation"]["candidate"]["wheel"]
        and data["qrels"] == facts["files"]["qrels"]
        and data["positives"] == 70
        and all(digest(HERE / k) == v for k, v in facts["helpers"].items())
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items()),
        "NanoQuora provenance",
    )
    audit_pairs(data, pin, expected_queries=50)
    audit_costs(data, pin, facts)
    yield from retrieval_records(
        pin,
        facts,
        data,
        origin="nanoquora",
        plan=PLAN,
        result=RESULT,
        evaluator="benchmarks/nano_rank.py",
        seconds=1500,
    )
