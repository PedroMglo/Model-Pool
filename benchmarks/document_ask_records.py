"""Audit bilingual page properties and requested-field outputs as separate trials."""

import math
from statistics import median

from additional_records import case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PINS = {
    "page-pair": (
        "aea5cc1e0cf3ff51df2da1d606f1b5b02c9f5232e8714b230d75d90c2938879b",
        "32f18c558684bb0da5eb8034c827a14a6a4e1ac03f43c43c2551b113ece29b16",
    ),
    "header-pair": (
        "bba6417d4980e8f2060435596c70dba9e3f3aaf3bd7868faa5a1a81b1999b0ea",
        "3822fe79be91131620314133566b2e092ad891621223d48fc34af93dabf9fb4f",
    ),
    "header-replay": (
        "f1d4219b74dc6730a9bb80fb184097a72b8cbfb9fb4841026a3cd448daa8a4c8",
        "4b7c8a7c2ba94757e520c1026b4685b0a285cda499b44246924f8a9346456ce1",
    ),
}
LANGS = {"pt", "en"}


def load(study):
    plan = HERE / (study + "-plan.json")
    report = HERE / "results" / (study + ".json")
    pin, results = read(plan), read(report)
    build = "headerfix" if study == "header-replay" else "metertext"
    installation = read(HERE / "results" / f"offline-{build}.json")["installation"]
    require(
        (digest(plan), digest(report)) == PINS[study]
        and digest(plan) == results["lock"]["plan"]
        and pin["worker_wheel"] == installation["candidate"]["wheel"]
        and pin["protocol"] == LOCK
        and pin["installed_files"] == 56
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and results["promotion"] is False
        and all(
            digest(HERE / k) == v
            for k, v in {**pin["helpers"], **pin.get("files", {})}.items()
        ),
        "Provenance",
    )
    return pin, results


def record(study, pin, lang, cap, domain, items, name, score, accepted=0, correct=0):
    n = len(items)
    times = sorted(r["wall"] for r in items)
    peak = max(r["peak"] for r in items)
    policy = pin["policy"]
    require(
        all(
            r["language"] is True
            and r["selected"] is True
            and 0 < r["wall"] <= r["case"] < pin["case_seconds"]
            and r["wall"] < policy["max_seconds"]
            and 0 < r["peak"] <= 1024 * policy["max_mib"]
            for r in items
        ),
        "Timing or routing",
    )
    page = study == "page-pair"
    evaluator = pin["score"] if page else pin["files"]["header_pair.py"]
    prompts = pin["prompts"][cap] if page else pin["prompts"]
    return Experiment(
        scope=Scope(
            protocol=LOCK,
            dataset=pin["dataset"],
            partition=seal([pin["sample"] if page else pin["requests"], domain]),
            origin="olmOCR-bench" if page else "en16931",
            split="replay" if study == "header-replay" else "diagnostic",
            capability=cap,
            language=lang,
            domain=domain,
            difficulty="3",
            risk="standard",
            hardware=pin["hardware"],
            channel="ask",
            budget=case_budget(policy, pin["case_seconds"]),
            universe=n,
            eligible=n,
        ),
        engine=pin["engine"],
        evaluator=evaluator,
        evidence=seal([PINS[study][1], cap, lang, domain, items]),
        preregistration=PINS[study][0],
        configuration=cap,
        configuration_sha256=seal(
            [pin["worker_wheel"], pin["models"], policy, prompts[lang]]
        ),
        metric=name,
        direction="max",
        score=score,
        cases=n,
        decisions=Decisions(
            accepted=accepted,
            correct=correct,
            failures=0,
            unambiguous=n,
            selected_correctly=n,
            traced=sum(bool(r["trace"]) for r in items),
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
            max_rss_kib=peak,
        ),
    )


def pages(pin, data):
    groups = data["groups"]
    caps = {"ocr", "analyze_document"}
    manifest = HERE / "olm-files.json"
    require(
        pin["dataset"] == digest(manifest)
        and pin["sample"]
        == {k: min(v["pdf_sha256"]) for k, v in read(manifest)["groups"].items()}
        and set(groups) == set(pin["sample"])
        and pin["score"] == digest(HERE / "page_pair_score.py")
        and pin["official"] == digest(HERE / "olm_score.py")
        and data["lock"]["events"] == {"server": 1, "worker": 28, "started": 29}
        and set(data["lock"]["files"])
        == {f"{g}-{l}-{c}" for g in groups for c in caps for l in LANGS},
        "Page coverage",
    )
    for g in groups.values():
        require(set(g) == caps, "Arms")
        ref = g["ocr"]["pt"]["checks"]
        for readings in g.values():
            require(
                set(readings) == LANGS
                and readings["pt"]["text"] == readings["en"]["text"],
                "Parity",
            )
            for r in readings.values():
                require(
                    r["checks"] == ref
                    and set(r["hits"]) <= set(ref)
                    and all(
                        type(v) is int and v > 0 and 0 <= r["hits"].get(k, 0) <= v
                        for k, v in ref.items()
                    )
                    and r["present"] is True
                    and not r["truncated"]
                    and r["trace"]
                    and r["status"] in ("ok", "partial")
                    and r["loads"] >= 1,
                    "Properties",
                )
    for cap in sorted(caps):
        for lang in sorted(LANGS):
            items = [g[cap][lang] for g in groups.values()]
            total = sum(sum(r["checks"].values()) for r in items)
            hits = sum(sum(r["hits"].values()) for r in items)
            require(total == 56, "Check count")
            yield record(
                "page-pair",
                pin,
                lang,
                cap,
                "document-property-sample",
                items,
                "property_pass_rate",
                hits / total,
            )


def headers(study, pin, data):
    groups = data["groups"]
    require(
        set(groups) == LANGS
        and data["lock"]["events"] == {"server": 1, "worker": 124, "started": 125},
        "Header coverage",
    )
    for lang, arms in groups.items():
        require(set(arms) == {"text", "image"}, "Modalities")
        for track, rows in arms.items():
            require(
                [(r["index"], r["present"]) for r in rows]
                == [(i, p) for i in range(31) for p in (True, False)],
                "Order",
            )
            for r in rows:
                require(
                    type(r["count"]) is int
                    and r["count"] >= 0
                    and r["loads"] == int(track == "image")
                    and r["status"] == ("ok" if r["count"] else "abstain")
                    and (not r["count"] or r["trace"])
                    and (not r["contains"] or (r["present"] and r["count"]))
                    and r["correct"] is (bool(r["contains"]) and r["count"] == 1),
                    "Header outcome",
                )
            for present in (True, False):
                items = [r for r in rows if r["present"] is present]
                accepted = sum(r["count"] > 0 for r in items)
                correct = sum(r["correct"] for r in items)
                metric = (
                    "exact_single_value" if present else "missing_target_abstention"
                )
                score = (correct if present else len(items) - accepted) / len(items)
                domain = "invoice-" + track + ("-present" if present else "-absent")
                yield record(
                    study,
                    pin,
                    lang,
                    "fields",
                    domain,
                    items,
                    metric,
                    score,
                    accepted,
                    correct,
                )


def records():
    yield from pages(*load("page-pair"))
    base, first = load("header-pair")
    new, second = load("header-replay")
    require(
        new
        == {
            **base,
            "engine": new["engine"],
            "worker_wheel": new["worker_wheel"],
            "first_plan": PINS["header-pair"][0],
            "baseline": PINS["header-pair"][1],
            "replay": digest(HERE / "header_replay.py"),
        }
        and new["engine"] != base["engine"],
        "Changed population",
    )
    yield from headers("header-pair", base, first)
    yield from headers("header-replay", new, second)
