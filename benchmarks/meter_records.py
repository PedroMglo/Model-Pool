"""Audit bilingual meter receipts. Keep both versions and identify reused data."""

import math
from statistics import mean, median

from additional_records import case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

BASE = "57174951818deb3789925f99e415a401353cc7c44afb4ebfb65184139d8c6344"
FIRST = "69ca8754bc2516aff30c8f399d5db6de13da5f2b37969ce1b5f39177a512e409"
PLAN = HERE / "meter-plan.json"
REPORT = HERE / "results/meter.json"
REPLAY = HERE / "meter-replay-plan.json"
REPEATED = HERE / "results/meter-replay.json"
PIN = "b2a00138009192f5d67eed83b4a39bdfdf779976cefd35f8815db14965c16cc1"
SECOND = "0e580eae174c3581fc85f413d9f7529de503fcc26b16237bca1bb1c77704f466"
DETECTORS = {"anomalies", "detect_anomalies"}


def cost(items):
    times = sorted(r["wall"] for r in items)
    return {
        "seconds": sum(times),
        "p50": median(times),
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "max_case": max(r["case"] for r in items),
        "peak": max(r["peak"] for r in items),
    }


def metric(cap, items):
    if cap == "forecast":
        return "six_hour_mae", "min", mean(r["future"]["engine"]["mae"] for r in items)
    if cap == "capacity_plan":
        return (
            "any_excess_accuracy",
            "max",
            mean(
                r["future"]["engine"]["excess"] == r["future"]["actual"] for r in items
            ),
        )
    if cap == "estimate_rate":
        return (
            "complete_checked_intervals",
            "max",
            mean(r.get("checked", False) for r in items),
        )
    return (
        "new_flag_at_injected_index",
        "max",
        mean(
            not a["target"] and b["target"]
            for a, b in zip(items[::2], items[1::2], strict=True)
        ),
    )


def audit(data, pin, baseline):
    require(
        data["promotion"] is False
        and set(data["groups"]) == set(data["lock"]["files"]) == {"pt", "en"}
        and len(pin["starts"]) == 16
        and set(pin["series"]) == {"tetouan", "steel"}
        and set(pin["prompts"])
        == DETECTORS | {"forecast", "capacity_plan", "estimate_rate"},
        "Scope",
    )
    for lang, groups in data["groups"].items():
        require(set(groups) == set(pin["series"]), "Origins")
        workers = 0
        for origin, ops in groups.items():
            require(set(ops) == set(pin["prompts"]), "Operations")
            for cap, d in ops.items():
                paired = cap in DETECTORS
                items = d["items"]
                require(
                    [(r["i"], r["fault"]) for r in items]
                    == [
                        (i, f)
                        for i in range(16)
                        for f in ([False, True] if paired else [False])
                    ]
                    and d["cost"] == cost(items),
                    "Order or cost",
                )
                control = baseline["groups"]["en"][origin][cap]["items"]
                for r, old in zip(items, control, strict=True):
                    i = r["i"]
                    partial = (
                        data["lock"]["plan"] == BASE
                        and lang == "pt"
                        and cap == "estimate_rate"
                        and i % 4 == 3
                    )
                    wrong_language = (
                        data["lock"]["plan"] == BASE
                        and lang == "pt"
                        and (
                            (cap == "estimate_rate" and i % 4 == 0)
                            or (cap == "anomalies" and i % 4 == 3)
                            or (cap == "detect_anomalies" and i % 4 == 1)
                        )
                    )
                    require(
                        r["selected"] is True
                        and r["status"] == ("partial" if partial else "ok")
                        and r["language"] is not wrong_language
                        and r["result"] == old["result"]
                        and len(r["trace"]) == 64
                        and 0 < r["wall"] <= r["case"] < pin["case_seconds"]
                        and r["wall"] < pin["policy"]["max_seconds"]
                        and 0 < r["peak"] <= pin["policy"]["max_mib"] * 1024
                        and r["workers"] == int(cap != "anomalies"),
                        "Trace or language",
                    )
                    workers += r["workers"]
                    if cap in ("estimate_rate", "capacity_plan"):
                        require(
                            r.get("checked", False) is not partial, "Independent check"
                        )
                    if paired:
                        require(
                            type(r["target"]) is bool
                            and type(r["others"]) is int
                            and 0 <= r["others"] <= 95
                            and (r["target"], r["others"])
                            == (old["target"], old["others"]),
                            "Perturbation",
                        )
                    if cap in ("forecast", "capacity_plan"):
                        f = r["future"]
                        other = ops["forecast"]["items"][i]["future"]
                        require(
                            type(f["actual"]) is bool
                            and f == old["future"]
                            and f["actual"] == other["actual"]
                            and all(
                                type(f[k]["excess"]) is bool
                                and f[k]["excess"] == other[k]["excess"]
                                and 0 <= f[k]["mae"]
                                and math.isclose(
                                    f[k]["mae"], other[k]["mae"], abs_tol=1e-8
                                )
                                for k in ("engine", "last", "day")
                            ),
                            "Future",
                        )
        require(
            data["lock"]["files"][lang]["events"]
            == {"worker": workers, "server": 1, "started": workers + 1},
            "Observer",
        )


def records():
    base = read(PLAN)
    before = read(REPORT)
    after = read(REPLAY)
    require(
        {
            **base,
            "engine": after["engine"],
            "worker_wheel": after["worker_wheel"],
            "original_plan": BASE,
            "first_report": FIRST,
            "files": {
                **base["files"],
                "meter_replay.py": digest(HERE / "meter_replay.py"),
            },
        }
        == after
        and base["engine"] != after["engine"],
        "Reused population",
    )
    for plan, report, expected, sha, build in (
        (PLAN, REPORT, BASE, FIRST, "pricerange"),
        (REPLAY, REPEATED, PIN, SECOND, "meterfix"),
    ):
        pin, data = read(plan), read(report)
        require(
            digest(plan) == expected == data["lock"]["plan"]
            and digest(report) == sha
            and pin["protocol"] == LOCK
            and pin["installed_files"] == 56
            and pin["worker_wheel"]
            == read(HERE / "results" / f"offline-{build}.json")["installation"][
                "candidate"
            ]["wheel"]
            and all(digest(HERE / k) == v for k, v in pin["files"].items()),
            "Provenance",
        )
        audit(data, pin, before)
        for lang, groups in data["groups"].items():
            for origin, ops in groups.items():
                for cap, d in ops.items():
                    items = d["items"]
                    n = len(items)
                    name, direction, score = metric(cap, items)
                    t = d["cost"]
                    accepted = n if cap == "capacity_plan" else 0
                    complete = sum(r["status"] == "ok" for r in items)
                    yield Experiment(
                        scope=Scope(
                            protocol=LOCK,
                            dataset=seal(pin["sources"][origin]),
                            partition=seal([pin["requests"], origin, cap]),
                            origin="meter-" + origin,
                            split="diagnostic" if build == "pricerange" else "replay",
                            capability=cap,
                            language=lang,
                            domain="hourly-energy",
                            difficulty="3",
                            risk="standard",
                            hardware=pin["hardware"],
                            channel="ask",
                            budget=case_budget(pin["policy"], pin["case_seconds"]),
                            universe=n,
                            eligible=n,
                        ),
                        engine=pin["engine"],
                        evaluator=pin["files"]["meter_score.py"],
                        evidence=seal([sha, lang, origin, cap, items]),
                        preregistration=expected,
                        configuration="meter-" + cap,
                        configuration_sha256=seal(
                            [
                                pin["worker_wheel"],
                                pin["prompts"][cap][lang],
                                pin["policy"],
                            ]
                        ),
                        metric=name,
                        direction=direction,
                        score=score,
                        cases=n,
                        decisions=Decisions(
                            accepted=accepted,
                            correct=round(accepted * score),
                            failures=n - complete,
                            unambiguous=n,
                            selected_correctly=complete,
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
