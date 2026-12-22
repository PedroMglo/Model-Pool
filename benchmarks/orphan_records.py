"""Audit orphan-recovery receipts without reading package sources or loading models."""

import math
from collections import Counter

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Experiment, Scope, seal

PIN = "c45d2f1539553b070f0509e914e2a429a67e52fc3933873cf323671f964b97a5"
SHA = "3345dfca33a6c1d7d21fbe2f8f97237533fea27bd11f144365bd8d893a8b2771"
PLAN = HERE / "orphan-plan.json"
REPORT = RESULTS / "orphan.json"
CONTROLS = {"embed", "embed_code", "sparse"}
METHODS = CONTROLS | {"consensus"}


def audit_costs(data, pin):
    runs = data["runs"]
    require(
        set(runs) == METHODS
        and sum(r["wall"] for r in runs.values())
        <= data["elapsed"]
        <= pin["case_seconds"],
        "Case budget",
    )
    for name, r in runs.items():
        slots = r["encoders"]
        require(
            set(slots)
            == (
                set(pin["models"])
                if name == "consensus"
                else set()
                if name == "sparse"
                else {name}
            )
            and 0 < r["wall"] < pin["arm_seconds"]
            and sum(b["seconds"] for b in slots.values()) <= r["wall"]
            and sum(b["calls"] for b in slots.values()) <= pin["max_steps_per_arm"],
            "Arm budget",
        )
        for cap, b in slots.items():
            require(
                b["calls"] == 6
                and b["channels"]
                == ({"pt": 3, "en": 3} if name == "consensus" else {"structured": 6})
                and 0 < b["first"] <= b["p95"] < pin["policy"]["max_seconds"]
                and 0 < b["p50"] <= b["p95"] <= b["seconds"] <= 6 * b["p95"]
                and 0 < b["peak_kib"] <= pin["policy"]["max_mib"] * 1024
                and all(
                    b[k] == runs[cap]["encoders"][cap][k]
                    for k in ("matrix", "first_pair")
                ),
                "Encoder parity or accounting",
            )


def audit_group(r, present):
    q = r["quality"]
    pair = q["consensus"]
    require(
        set(q) == METHODS | {"adaptive", "average"} and set(r["against"]) == CONTROLS,
        "Methods",
    )
    for v in q.values():
        require(
            all(type(x) is int for x in v.values())
            and v["queries"] == 48
            and v["present"] == present
            and v["accepted"] == v["correct"] + v["wrong"] == 48 - v["review"]
            and 0 <= v["correct"] <= v["accepted"] <= present
            and 0 <= v["wrong_on_missing"] <= min(v["wrong"], 48 - present)
            and v["utility"] == v["correct"] - 10 * v["wrong"],
            "Accounting",
        )
    require(
        r["escalated"] is (q["embed_code"]["accepted"] < 36)
        and q["adaptive"] == (pair if r["escalated"] else q["embed_code"]),
        "Escalation",
    )
    for k, t in r["against"].items():
        c = q[k]
        require(
            all(type(x) is int and x >= 0 for x in t.values())
            and t["gained"] <= pair["correct"]
            and t["lost"] <= c["correct"]
            and t["gained"] - t["lost"] == pair["correct"] - c["correct"]
            and t["shared_errors"] + t["new_errors"] == pair["wrong"]
            and t["shared_errors"] + t["avoided"] == c["wrong"]
            and t["same_wrong_target"] <= t["shared_errors"],
            "Pairing",
        )
        if k != "sparse":
            require(
                t["gained"] == t["new_errors"] == 0
                and t["same_wrong_target"] == pair["wrong"]
                and 0 <= r["conflicts"] <= c["accepted"] - pair["accepted"],
                "Consensus is a subset",
            )


def audit(data, pin):
    correction = data["lock"]["correction"]
    expected = {"worker": 300, "server": 1, "cli": 12}
    starts = sum(expected.values())
    require(
        set(data["tracks"]) == set(pin["tracks"]) == {"complete", "missing"}
        and data["promotion"] is False
        and data["lock"]["events"] == {"started": starts, **expected}
        and correction["adapter"] == digest(HERE / "orphan_reconcile.py")
        and correction["expected_original"] == 314
        and correction["expected_corrected"] == starts
        and correction["before_scoring"]
        == "0a58102d989cf5b8374f701d6fe0f81151e245fbf7e7d74e4d275e4ede794368"
        and set(data["lock"]["files"])
        == {name + "-" + track for name in pin["packages"] for track in pin["tracks"]},
        "Scope or observer",
    )
    for track, d in data["tracks"].items():
        groups = d["groups"]
        summary = d["summary"]
        require(
            set(groups) == set(pin["packages"]) == set(pin["dataset"])
            and len(groups) == 6,
            "Packages",
        )
        for r in groups.values():
            audit_group(r, 48 if track == "complete" else 36)
            audit_costs(r, pin)
        for k, v in summary["quality"].items():
            for field in (
                "queries",
                "present",
                "accepted",
                "correct",
                "wrong",
                "wrong_on_missing",
                "review",
                "utility",
            ):
                require(
                    v[field] == sum(r["quality"][k][field] for r in groups.values()),
                    "Totals",
                )
            require(
                v["precision"]
                == (v["correct"] / v["accepted"] if v["accepted"] else None)
                and v["coverage"] == v["accepted"] / 288,
                "Rates",
            )
        require(
            set(summary["quality"]) == METHODS | {"adaptive", "average"}
            and set(summary["cost"]) == METHODS
            and set(summary["against"]) == CONTROLS
            and summary["conflicts"] == sum(r["conflicts"] for r in groups.values())
            and summary["escalations"] == sum(r["escalated"] for r in groups.values()),
            "Summary scope",
        )
        for k, summary_cost in summary["cost"].items():
            t = sum(r["runs"][k]["wall"] for r in groups.values())
            n = summary["quality"][k]["correct"]
            require(
                math.isclose(summary_cost["seconds"], t)
                and summary_cost["calls"]
                == {"embed": 36, "embed_code": 36, "consensus": 72, "sparse": 0}[k]
                and (
                    math.isclose(summary_cost["ms_per_correct"], 1000 * t / n)
                    if n
                    else summary_cost["ms_per_correct"] is None
                ),
                "Costs",
            )
        for k, comparison in summary["against"].items():
            v = Counter()
            deltas = []
            for r in groups.values():
                v.update(r["against"][k])
                deltas.append(
                    r["quality"]["consensus"]["utility"] - r["quality"][k]["utility"]
                )
            wins, losses = sum(x > 0 for x in deltas), sum(x < 0 for x in deltas)
            n = wins + losses
            p = (
                min(
                    1,
                    2
                    * sum(math.comb(n, i) for i in range(min(wins, losses) + 1))
                    / 2**n,
                )
                if n
                else None
            )
            require(
                comparison
                == {
                    **v,
                    "utility_delta": sum(deltas),
                    "sign": {"wins": wins, "losses": losses, "tied": 6 - n, "p": p},
                },
                "Comparisons",
            )


def records():
    pin, data = read(PLAN), read(REPORT)
    require(
        digest(PLAN) == data["lock"]["plan"] == PIN
        and digest(REPORT) == SHA
        and data["adapter"] == pin["files"]["orphan_score.py"]
        and pin["protocol"] == LOCK
        and pin["wheel"]
        == read(RESULTS / "offline-planlang.json")["installation"]["candidate"]["wheel"]
        and all(digest(HERE / k) == v for k, v in pin["files"].items()),
        "Provenance",
    )
    audit(data, pin)
    for track, part in data["tracks"].items():
        for name, r in sorted(part["groups"].items()):
            for method in sorted(METHODS):
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=seal(pin["dataset"][name]),
                        partition=seal([pin["dataset"][name]["order"], track]),
                        origin="help-" + name,
                        split="diagnostic",
                        capability="embed_code",
                        language="en",
                        domain="orphan-" + track,
                        difficulty="3",
                        risk="standard",
                        hardware=None,
                        channel="reference" if method == "sparse" else "joint",
                        universe=48,
                        eligible=48,
                        budget=case_budget(pin["policy"], pin["case_seconds"]),
                    ),
                    engine=pin["engine"],
                    evaluator=data["adapter"],
                    evidence=SHA,
                    preregistration=PIN,
                    configuration=method,
                    configuration_sha256=seal([pin, method]),
                    metric="correct_minus_ten_errors_per_query",
                    score=r["quality"][method]["utility"] / 48,
                    direction="max",
                    cases=48,
                )
