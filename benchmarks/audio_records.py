"""Audit only the directly measured ask results of the audio metadata build."""

from collections import Counter

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "audio-info-plan.json"
REPORT = RESULTS / "audio-info.json"


def audit(report, pin):
    counts = pin["counts"]
    n = sum(counts.values())
    require(
        n == 114
        and set(counts) == set(pin["groups"]) == set(pin["packages"])
        and len(set(pin["groups"].values())) == len(counts) == 6
        and set(pin["prompts"]) == {"pt", "en"}
        and report["promotion"] is False
        and report["formats"] == {".oga": 67, ".ogg": 4, ".wav": 43}
        and set(report["arms"]) == {"before", "after"},
        "Audio inventory",
    )
    for arm, data in report["arms"].items():
        current = arm == "after"
        require(
            set(data["groups"]) == set(counts)
            and 0 < data["seconds"] <= pin["seconds"]
            and data["structured_correct"] == (n if current else None)
            and data["distinct_language_hits"]
            == (2 * pin["distinct"] if current else 0),
            "Audio coverage",
        )
        totals = Counter()
        for name, group in data["groups"].items():
            require(set(group) == set(pin["prompts"]), "Languages")
            for sample in group.values():
                status, t = sample["status"], sample["timings"]
                require(
                    all(type(v) is int and v > 0 for v in status.values())
                    and sum(status.values()) == counts[name]
                    and t["loads"] == 0
                    and 0
                    < t["p50"]
                    <= t["p95"]
                    <= t["max"]
                    <= pin["policy"]["max_seconds"]
                    and t["max"] <= t["seconds"] <= data["seconds"]
                    and 0 <= t["peak_kib"] <= pin["policy"]["max_mib"] * 1024
                    and (not current or t["peak_kib"] > 0),
                    "Audio measurement",
                )
                totals.update(status)
        workers = 3 * n if current else totals["incomplete_or_incorrect"]
        require(
            totals == data["totals"]
            and totals
            == (
                {"ok": 2 * n}
                if current
                else {
                    "clarify": 28,
                    "incomplete_or_incorrect": 66,
                    "unsupported_format": 134,
                }
            )
            and data["events"]
            == {"server": 1, "started": workers + 1, "worker": workers},
            "Audio totals",
        )


def records():
    pin, report = read(PLAN), read(REPORT)
    require(
        report["plan"]
        == digest(PLAN)
        == "4decf892f3d3caf48a482b503aacdd91ee97cbf54786399b45b600b87a687286"
        and digest(REPORT)
        == "68a7486e3240bb03804e9b6ea6aa6fdad665fc3e054730af10f90bb1f245e79d"
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Audio provenance",
    )
    audit(report, pin)
    data = report["arms"]["after"]
    for name, group in sorted(data["groups"].items()):
        n = pin["counts"][name]
        for lang, sample in sorted(group.items()):
            t = sample["timings"]
            hits = sample["status"]["ok"]
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=pin["groups"][name],
                    partition=seal(
                        [pin["ordered_inputs"], name, lang, pin["prompts"][lang]]
                    ),
                    origin=name,
                    split="diagnostic",
                    capability="media_info",
                    language=lang,
                    domain="audio_headers",
                    difficulty="1",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="ask",
                    universe=n,
                    eligible=n,
                    budget=case_budget(pin["policy"], 20),
                ),
                engine=data["engine"],
                evaluator=pin["helpers"]["audio_info_score.py"],
                evidence=digest(REPORT),
                preregistration=digest(PLAN),
                configuration="audio_info",
                configuration_sha256=seal([pin["wheels"]["after"], pin["policy"]]),
                metric="correct_per_case",
                score=hits / n,
                direction="max",
                cases=n,
                decisions=Decisions(
                    accepted=n,
                    correct=hits,
                    verified=None,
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
                    total_ms=t["seconds"] * 1000,
                    p50_ms=t["p50"] * 1000,
                    p95_ms=t["p95"] * 1000,
                    max_rss_kib=t["peak_kib"],
                ),
            )
