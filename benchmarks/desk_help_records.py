"""Audit indexed help searches without attributing the viewer's work to the engine."""

import json

from additional_records import case_budget
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "desk-help-plan.json"
SOURCE = HERE / "results/desk-help.json"
LOCALES = {"en": "en", "pt": "pt-PT"}
LIVE = {"native", "fusion", "separate"}
METHODS = LIVE | {"reuse", "e5", "withhold"}


def read(path):
    return json.loads(path.read_bytes())


def check_differences(rows, loss, n):
    require(set(rows) == METHODS - {"separate"}, "Missing comparator")
    for name, pair in rows.items():
        require(
            pair["n"] == pair["units"] == n
            and pair["improved"] + pair["worse"] + pair["unchanged"] == n
            and pair["delta"] == (loss[name] - loss["separate"]) / n
            and pair["interval"][0] <= pair["interval"][1],
            "Unpaired savings",
        )


def audit(pin, data):
    n, jobs = pin["pairs"], pin["jobs"]
    require(
        pin["protocol"] == data["protocol"] == LOCK
        and digest(PLAN) == data["plan"]
        and pin["delivery"] == digest(HERE / "results/delivery-reviewgate.json")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["adapter"] == digest(HERE / "desk_help_score.py")
        and data["paired"] == digest(HERE / "paired.py")
        and data["ranks"] == digest(HERE / "passage_score.py")
        and set(pin["languages"]) == set(data["results"]) == set(LOCALES)
        and set(pin["arms"]) == LIVE
        and pin["tracks"] == ["present", "removed"]
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        "Help receipts",
    )
    workers = cli = 0
    for result in data["results"].values():
        total = dict.fromkeys(METHODS, 0)
        for track in pin["tracks"]:
            present = track == "present"
            batch = result[track]
            hits = batch["shortlist_hits"]
            rows = batch["methods"]
            require(set(rows) == METHODS and 0 <= hits <= n * present, "Population")
            for name, r in rows.items():
                a, c, w, h = (
                    r[k] for k in ("accepted", "correct", "wrong", "withheld")
                )
                require(
                    n == r["cases"] == a + h
                    and a == c + w
                    and 0 <= c <= hits
                    and min(w, h) >= 0
                    and (name != "withhold" or a == 0)
                    and r["coverage"] == a / n
                    and r["precision"] == (c / a if a else None)
                    and r["loss"] == 10 * w + present * h
                    and ("cost" in r) == (name in LIVE),
                    "Help outcomes",
                )
                total[name] += r["loss"]
                if name in LIVE:
                    cost = r["cost"]
                    peak = cost["max_rss_kib"]
                    require(
                        cost["parity"] == jobs
                        and 0
                        < cost["p50_ms"]
                        <= cost["p95_ms"]
                        <= cost["max_ms"]
                        <= 1000 * pin["policy"]["max_seconds"]
                        and cost["max_ms"] <= cost["total_ms"] <= n * cost["max_ms"]
                        and cost["loads"]
                        == {
                            "native": 0,
                            "fusion": n,
                            "separate": rows["native"]["accepted"],
                        }[name]
                        and (
                            0 < peak <= 1024 * pin["policy"]["max_mib"]
                            if cost["loads"]
                            else peak == 0
                        ),
                        "Help cost",
                    )
                    cli += jobs
                    workers += cost["loads"]
            check_differences(
                batch["savings"], {k: v["loss"] for k, v in rows.items()}, n
            )
        check_differences(result["paired_savings"], total, n)
        main = result["present"]["methods"]["separate"]
        flags = {
            "precision": (main["precision"] or 0) < 0.98,
            "coverage": main["coverage"] < 0.5,
            "false_on_missing": result["removed"]["methods"]["separate"]["accepted"]
            > 0,
            "paired_loss": any(
                total[m] <= total["separate"] for m in METHODS - {"separate"}
            ),
        }
        require(
            total == result["combined_loss"]
            and result["blockers"] == [k for k, v in flags.items() if v],
            "Transfer verdict",
        )
    # All lexical winners were unique in this run. Both E5 arms also ran for each parity sample.
    require(
        workers == 2 * n * len(LOCALES) * len(pin["tracks"]), "Unexpected model count"
    )
    workers += 2 * jobs * 2 * len(LOCALES) * len(pin["tracks"])
    require(
        data["events"]
        == {
            "worker": workers,
            "cli": cli,
            "server": jobs,
            "started": workers + cli + jobs,
        },
        "Observer counts",
    )


def records():
    pin, data = read(PLAN), read(SOURCE)
    audit(pin, data)
    for lang, result in data["results"].items():
        for track in pin["tracks"]:
            for name, r in result[track]["methods"].items():
                cost = r.get("cost")
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=pin["dataset"],
                        partition=seal([pin["partition"], lang, track]),
                        origin="gnome-help",
                        split="evaluation" if track == "present" else "diagnostic",
                        capability="rerank",
                        language=LOCALES[lang],
                        domain="desktop-help",
                        difficulty="2-3",
                        risk="standard",
                        hardware=pin["hardware"],
                        budget=case_budget(pin["policy"], pin["case_seconds"]),
                        channel="reference" if name == "withhold" else "joint",
                        universe=pin["eligible"],
                        eligible=r["cases"],
                    ),
                    engine=pin["engine"],
                    evaluator=data["adapter"],
                    evidence=digest(SOURCE),
                    configuration=name,
                    configuration_sha256=seal(
                        [pin["delivery"], pin["model"], name, pin["policy"]]
                    ),
                    metric="loss_per_topic_10",
                    direction="min",
                    score=r["loss"] / r["cases"],
                    cases=r["cases"],
                    decisions=Decisions(
                        accepted=r["accepted"],
                        correct=r["correct"],
                        failures=0,
                        traced=r["cases"] if cost else None,
                        budget_violations=0 if cost else None,
                    ),
                    resources=Resources(
                        **{
                            k: cost[k]
                            for k in ("p50_ms", "p95_ms", "max_rss_kib", "total_ms")
                        }
                    )
                    if cost and cost["max_rss_kib"]
                    else None,
                    preregistration=digest(PLAN),
                )
