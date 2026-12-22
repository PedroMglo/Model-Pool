"""Audit conditional execution, including the cost of actual second opinions."""

import math
from collections import Counter

import orphan_records as baseline
from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Scope, seal

PIN = "926d18285dede1a700ed4360396c7157956818bf56d25a71d7273489b29a8b80"
SHA = "cf388880adc8af761a09e966b6cd1879f036ffe5a1948683ccd62c5df868c5c0"
PLAN = HERE / "link-policy-plan.json"
REPORT = RESULTS / "link-policy.json"
CONTROLS = baseline.METHODS
ALL = CONTROLS | {"adaptive"}


def audit_case(case, pin, track):
    quality = case["quality"]
    runs = case["runs"]
    require(
        set(quality) == set(runs) == ALL and set(case["against"]) == CONTROLS, "Arms"
    )
    present = 48 if track == "complete" else 36
    for v in quality.values():
        require(
            all(type(x) is int for x in v.values())
            and v["queries"] == 48
            and v["present"] == present
            and 0 <= v["correct"] <= v["accepted"] <= (36 if track == "missing" else 48)
            and v["accepted"] == v["correct"] + v["wrong"] == 48 - v["review"]
            and 0 <= v["wrong_on_missing"] <= min(v["wrong"], 48 - present)
            and v["wrong"] - v["wrong_on_missing"] <= present - v["correct"]
            and v["utility"] == v["correct"] - 10 * v["wrong"],
            "Population",
        )
    escalated = quality["embed_code"]["accepted"] < pin["trigger"]
    selected = "consensus" if escalated else "embed_code"
    chosen = quality["adaptive"]
    require(case["escalated"] is escalated and chosen == quality[selected], "Branch")
    for name in CONTROLS:
        c = quality[name]
        diff = case["against"][name]
        require(
            all(type(x) is int and x >= 0 for x in diff.values())
            and diff["gained"] <= chosen["correct"]
            and diff["lost"] <= c["correct"]
            and diff["gained"] - diff["lost"] == chosen["correct"] - c["correct"]
            and diff["shared_errors"] + diff["new_errors"] == chosen["wrong"]
            and diff["shared_errors"] + diff["avoided"] == c["wrong"]
            and diff["same_wrong_target"] <= diff["shared_errors"],
            "Pair totals",
        )
        if name == selected:
            require(
                diff["gained"]
                == diff["lost"]
                == diff["avoided"]
                == diff["new_errors"]
                == 0
                and diff["same_wrong_target"] == chosen["wrong"],
                "Different branch outcomes",
            )
    baseline.audit_costs({**case, "runs": {k: runs[k] for k in CONTROLS}}, pin)
    active = runs["adaptive"]
    parts = active["encoders"]
    require(
        set(parts) == ({"embed_code", "embed"} if escalated else {"embed_code"})
        and 0 < active["wall"] < pin["arm_seconds"]
        and sum(v["seconds"] for v in parts.values()) <= active["wall"]
        and sum(v["wall"] for v in runs.values()) <= case["elapsed"],
        "Escalation cost",
    )
    for k, b in parts.items():
        ref = runs[k]["encoders"][k]
        require(
            all(
                b[key] == ref[key]
                for key in ("first_pair", "matrix", "channels", "calls")
            )
            and 0 < b["peak_kib"] <= pin["policy"]["max_mib"] * 1024
            and 0 < b["first"] <= b["p95"] < pin["policy"]["max_seconds"]
            and 0 < b["p50"] <= b["p95"] <= b["seconds"] <= b["p95"] * 6,
            "Escalation trace",
        )


def audit(data, pin):
    lock = data["lock"]
    require(
        set(data["tracks"]) == set(pin["tracks"]) == {"complete", "missing", "decoys"}
        and len(set(pin["packages"])) == len(pin["packages"]) == 6
        and pin["trigger"] == 36
        and data["promotion"] is False
        and set(lock["files"])
        == {k + "-" + t for k in pin["packages"] for t in pin["tracks"]},
        "Campaign",
    )
    workers = 0
    for track, d in data["tracks"].items():
        groups = d["groups"]
        summary = d["summary"]
        require(
            set(groups) == set(pin["packages"])
            and set(summary["cost"]) == set(summary["quality"]) == ALL
            and set(summary["against"]) == CONTROLS,
            "Scope",
        )
        for i, k in enumerate(pin["packages"]):
            audit_case(groups[k], pin, track)
            require(
                groups[k]["conditional_first"]
                is ((i + pin["tracks"].index(track)) % 2 == 0),
                "Order",
            )
        valid = sorted(
            k
            for k, g in groups.items()
            if (q := g["quality"]["adaptive"])["accepted"] >= 24
            and 100 * q["correct"] >= 98 * q["accepted"]
        )
        require(
            valid == summary["within_thresholds"]
            and summary["escalations"] == sum(g["escalated"] for g in groups.values()),
            "Thresholds",
        )
        for k in ALL:
            v = summary["quality"][k]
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
                    v[field] == sum(g["quality"][k][field] for g in groups.values()),
                    "Totals",
                )
            require(
                v["precision"]
                == (v["correct"] / v["accepted"] if v["accepted"] else None)
                and v["coverage"] == v["accepted"] / 288,
                "Rates",
            )
            cost = summary["cost"][k]
            parts = [
                slot
                for g in groups.values()
                for slot in g["runs"][k]["encoders"].values()
            ]
            wall = math.fsum(g["runs"][k]["wall"] for g in groups.values())
            require(
                cost["calls"] == sum(b["calls"] for b in parts)
                and cost["max_worker_or_server_kib"]
                == max((b["peak_kib"] for b in parts), default=None)
                and math.isclose(cost["seconds"], wall)
                and (
                    math.isclose(cost["ms_per_correct"], 1000 * wall / v["correct"])
                    if v["correct"]
                    else cost["ms_per_correct"] is None
                ),
                "Cost totals",
            )
            workers += cost["calls"]
        for k, comp in summary["against"].items():
            counter = Counter()
            shifts = []
            for g in groups.values():
                counter.update(g["against"][k])
                shifts.append(
                    g["quality"]["adaptive"]["utility"] - g["quality"][k]["utility"]
                )
            wins, losses = sum(v > 0 for v in shifts), sum(v < 0 for v in shifts)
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
                comp
                == {
                    **counter,
                    "utility_delta": sum(shifts),
                    "sign": {"wins": wins, "losses": losses, "tied": 6 - n, "p": p},
                },
                "Effect",
            )
    expected = {"cli": 12, "server": 1, "worker": workers + 12}
    require(
        lock["events"] == {**expected, "started": sum(expected.values())},
        "Observed calls",
    )


def records():
    pin, data = read(PLAN), read(REPORT)
    require(
        digest(PLAN) == data["lock"]["plan"] == PIN
        and digest(REPORT) == SHA
        and data["adapter"] == pin["files"]["link_score.py"]
        and pin["protocol"] == LOCK
        and pin["previous"] == baseline.PIN
        and pin["simulation"] == baseline.SHA
        and pin["wheel"]
        == read(RESULTS / "offline-planlang.json")["installation"]["candidate"]["wheel"]
        and all(digest(HERE / k) == v for k, v in pin["files"].items()),
        "Provenance",
    )
    audit(data, pin)
    for track, part in sorted(data["tracks"].items()):
        for name, g in sorted(part["groups"].items()):
            for method in sorted(ALL):
                q = g["quality"][method]
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=seal(pin["dataset"][name]),
                        partition=seal([pin["order"][name], track]),
                        origin="manual-" + name,
                        split="diagnostic",
                        capability="embed_code",
                        language="en",
                        domain="conditional-" + track,
                        difficulty="3",
                        risk="standard",
                        hardware=pin["hardware"],
                        channel="reference" if method == "sparse" else "joint",
                        universe=48,
                        eligible=48,
                        budget=case_budget(pin["policy"], pin["case_seconds"]),
                    ),
                    engine=pin["engine"],
                    evaluator=data["adapter"],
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
