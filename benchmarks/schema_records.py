"""Audit bilingual exact key lists with controlled changes to the source spelling."""

import math
from statistics import median

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PINS = {
    "schema-pair": (
        "a412c8b7b90fc3644d92bf860029ce4a88571ae74a09c2e82f8eedacd089b5dc",
        "0f66cdc7593eeb2fa724997d6e356dfaa8d1ff04b2fa7fc4ddbc31f7031f9c85",
    ),
    "schema-replay": (
        "4bbc1e41fae001dc50c9ed12e8b563dc0902007715800f12204c801fee0a95ae",
        "59e3f97ebfb00c012e961091bb1dd8d583224259e95ab7ca6df8b5d11f7f2c8d",
    ),
}


def load(study):
    plan = HERE / (study + "-plan.json")
    report = RESULTS / (study + ".json")
    pin, data = read(plan), read(report)
    build = "avtext" if study == "schema-pair" else "jsonkeys"
    lock = data["lock"]
    require(
        (digest(plan), digest(report)) == PINS[study]
        and lock["plan"] == digest(plan)
        and pin["protocol"] == LOCK
        and pin["wheel"]
        == read(RESULTS / ("offline-" + build + ".json"))["installation"]["candidate"][
            "wheel"
        ]
        and pin["installed"] == 56
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and all(digest(HERE / k) == v for k, v in pin["files"].items())
        and lock["events"] == {"started": 81, "worker": 80, "server": 1}
        and len(lock["files"]) == 80
        and len(pin["dataset"]) == 20
        and data["promotion"] is False,
        "Provenance",
    )
    if study == "schema-replay":
        require(
            (pin["first_plan"], pin["baseline"]) == PINS["schema-pair"]
            and pin["replay"] == digest(HERE / "schema_replay.py"),
            "Replay",
        )
    return pin, data


def experiments(study, pin, data):
    policy = pin["policy"]
    gold = {}
    require(set(data["groups"]) == {"original", "escaped"}, "Encoding")
    for arm, group in data["groups"].items():
        require(set(group) == {"pt", "en"}, "Language")
        for lang, rows in group.items():
            require(len(rows) == 20, "Population")
            for i, r in enumerate(rows):
                require(
                    i == r["index"]
                    and f"{i}-{arm}-{lang}.json" in data["lock"]["files"]
                    and r["selected"]
                    and r["language"]
                    and r["trace"]
                    and r["loads"] == 0
                    and 0 < r["wall"] <= r["case"] < pin["case_seconds"]
                    and r["wall"] < policy["max_seconds"]
                    and 0 < r["peak"] <= 1024 * policy["max_mib"]
                    and r["status"] == ("partial" if r["truncated"] else "ok")
                    and 0 <= r["correct_positions"] <= r["emitted"] <= r["n"]
                    and r["emitted"] > 0
                    and gold.setdefault(i, (r["reference"], r["n"]))
                    == (r["reference"], r["n"])
                    and (r["ordered"] == r["reference"])
                    == (r["correct_positions"] == r["n"])
                    and r["exact"]
                    is (r["status"] == "ok" and r["ordered"] == r["reference"]),
                    "Key list or trace",
                )
            n = len(rows)
            times = sorted(r["wall"] for r in rows)
            exact = sum(r["exact"] for r in rows)
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(pin["dataset"]),
                    partition=seal([pin["dataset"], arm]),
                    origin="jsonschema-specifications",
                    split="replay" if study == "schema-replay" else "diagnostic",
                    capability="inspect_code",
                    language=lang,
                    domain="json-keys-" + arm,
                    difficulty="2",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="ask",
                    budget=case_budget(policy, pin["case_seconds"]),
                    universe=n,
                    eligible=n,
                ),
                engine=pin["engine"],
                evaluator=pin["files"]["schema_pair.py"],
                evidence=seal([PINS[study][1], arm, lang, rows]),
                preregistration=PINS[study][0],
                configuration="json-keys",
                configuration_sha256=seal([pin["wheel"], policy, pin["prompts"][lang]]),
                metric="exact_key_list",
                direction="max",
                score=exact / n,
                cases=n,
                decisions=Decisions(
                    accepted=sum(r["status"] == "ok" for r in rows),
                    correct=exact,
                    failures=0,
                    unambiguous=n,
                    selected_correctly=n,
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
                    total_ms=sum(times) * 1000,
                    p50_ms=median(times) * 1000,
                    p95_ms=times[math.ceil(0.95 * n) - 1] * 1000,
                    max_rss_kib=max(r["peak"] for r in rows),
                ),
            )


def records():
    for study in PINS:
        yield from experiments(study, *load(study))
