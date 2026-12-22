"""Audit the structural cross-check without exposing the private answer key."""

import math
from collections import Counter

import orphan_records as base
from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Scope, seal

PIN = "9aa9c44230b509cb365d1021f3d81f36fe74fee4de5ff1033691bcb8b54b11b1"
SHA = "4843ee71fda9f130c9ecb322e67687073333ba630e25bbbed766d5e210defeb2"
PLAN = HERE / "parameter-plan.json"
REPORT = RESULTS / "parameter.json"
METHODS = base.METHODS | {"signature", "checked"}


def audit_case(case, pin, track):
    q, runs, b = case["quality"], case["runs"], case["branches"]
    require(
        set(q) == set(runs) == METHODS
        and set(case["against"]) == METHODS - {"checked"}
        and set(b) == {"veto", "escalated", "structural", "confirmed"},
        "Arms",
    )
    present = 48 if track == "complete" else 36
    for v in [*q.values(), *case["ablations"].values()]:
        require(
            all(type(x) is int for x in v.values())
            and v["queries"] == 48
            and v["present"] == present
            and 0 <= v["correct"] <= min(present, v["accepted"])
            and v["accepted"] == v["correct"] + v["wrong"] == 48 - v["review"]
            and v["accepted"] <= 48
            and 0 <= v["wrong_on_missing"] <= min(v["wrong"], 48 - present)
            and v["wrong"] - v["wrong_on_missing"] <= present - v["correct"]
            and v["utility"] == v["correct"] - 10 * v["wrong"],
            "Population",
        )
    require(
        all(
            v["n"] == v["correct"] + v["wrong"] and min(v.values()) >= 0
            for v in b.values()
        ),
        "Branch",
    )
    for field in ("correct", "wrong"):
        require(
            b["confirmed"][field] <= b["escalated"][field]
            and q["checked"][field] == b["structural"][field] + b["confirmed"][field]
            and q["embed_code"][field]
            == b["structural"][field] + b["escalated"][field] + b["veto"][field]
            and case["ablations"]["strict"][field] == b["structural"][field]
            and case["ablations"]["without_e5"][field]
            == q["embed_code"][field] - b["veto"][field]
            and case["ablations"]["without_bypass"][field] <= q["consensus"][field],
            "Branch mass",
        )
    for k, d in case["against"].items():
        require(
            all(type(x) is int and x >= 0 for x in d.values())
            and d["gained"] - d["lost"] == q["checked"]["correct"] - q[k]["correct"]
            and d["shared_errors"] + d["new_errors"] == q["checked"]["wrong"]
            and d["shared_errors"] + d["avoided"] == q[k]["wrong"]
            and d["same_wrong_target"] <= d["shared_errors"],
            "Pair totals",
        )
    base.audit_costs({**case, "runs": {k: runs[k] for k in base.METHODS}}, pin)
    active = runs["checked"]
    parts = active["encoders"]
    require(
        set(parts)
        == ({"embed_code", "embed"} if b["escalated"]["n"] else {"embed_code"})
        and not runs["signature"]["encoders"]
        and 0 < runs["signature"]["wall"] < pin["arm_seconds"]
        and sum(v["seconds"] for v in parts.values())
        <= active["wall"]
        < pin["arm_seconds"]
        and sum(r["wall"] for r in runs.values()) <= case["elapsed"],
        "Budget",
    )
    for k, v in parts.items():
        ref = runs[k]["encoders"][k]
        require(
            all(
                v[key] == ref[key]
                for key in ("first_pair", "matrix", "channels", "calls")
            )
            and 0 < v["peak_kib"] <= pin["policy"]["max_mib"] * 1024
            and 0 < v["first"] <= v["p95"] < pin["policy"]["max_seconds"]
            and 0 < v["p50"] <= v["p95"] <= v["seconds"] <= v["p95"] * 6,
            "Escalation trace",
        )


def audit(data, pin):
    lock = data["lock"]
    require(
        set(data["tracks"]) == set(pin["tracks"]) == {"complete", "decoys"}
        and len(set(pin["packages"])) == len(pin["packages"]) == 4
        and data["promotion"] is False
        and set(lock["files"])
        == {p + "-" + t for p in pin["packages"] for t in pin["tracks"]},
        "Scope",
    )
    workers = 0
    for track, d in data["tracks"].items():
        groups = d["groups"]
        require(
            set(groups) == set(pin["packages"]) and set(d["quality"]) == METHODS,
            "Groups",
        )
        for g in groups.values():
            audit_case(g, pin, track)
        for k, r in d["quality"].items():
            mass = Counter()
            for g in groups.values():
                mass.update(g["quality"][k])
            calls = sum(
                v["calls"]
                for g in groups.values()
                for v in g["runs"][k]["encoders"].values()
            )
            workers += calls
            require(
                all(r[f] == n for f, n in mass.items())
                and calls == r["calls"]
                and math.isclose(
                    r["wall"], sum(g["runs"][k]["wall"] for g in groups.values())
                )
                and r["coverage"] == r["accepted"] / 192
                and r["precision"]
                == (r["correct"] / r["accepted"] if r["accepted"] else None),
                "Totals",
            )
    require(
        lock["events"]
        == {"worker": workers + 8, "cli": 8, "server": 1, "started": workers + 17},
        "Observer",
    )


def records():
    pin, data = read(PLAN), read(REPORT)
    require(
        digest(PLAN) == data["lock"]["plan"] == PIN
        and digest(REPORT) == SHA
        and pin["protocol"] == LOCK
        and pin["wheel"]
        == read(RESULTS / "offline-avtext.json")["installation"]["candidate"]["wheel"]
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and all(digest(HERE / k) == v for k, v in pin["files"].items()),
        "Provenance",
    )
    audit(data, pin)
    for track, d in sorted(data["tracks"].items()):
        for name, g in sorted(d["groups"].items()):
            for method in sorted(METHODS):
                q = g["quality"][method]
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=seal(pin["dataset"][name]),
                        partition=seal([pin["dataset"][name]["order"], track]),
                        origin="manual-" + name,
                        split="diagnostic",
                        capability="embed_code",
                        language="en",
                        domain="parameters-" + track,
                        difficulty="3",
                        risk="standard",
                        hardware=pin["hardware"],
                        channel="reference"
                        if method in ("sparse", "signature")
                        else "joint",
                        universe=48,
                        eligible=48,
                        budget=case_budget(pin["policy"], pin["case_seconds"]),
                    ),
                    engine=pin["engine"],
                    evaluator=pin["files"]["parameter_score.py"],
                    evidence=seal([SHA, name, track]),
                    preregistration=PIN,
                    configuration=method,
                    configuration_sha256=seal([PIN, method]),
                    metric="correct_minus_ten_errors_per_query",
                    score=q["utility"] / 48,
                    direction="max",
                    cases=48,
                    decisions=Decisions(
                        accepted=q["accepted"], correct=q["correct"], failures=0
                    ),
                )
