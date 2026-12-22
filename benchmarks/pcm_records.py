"""Aggregate independent file-header evaluations by corpus, never by recording locale."""

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "pcm-queue-plan.json"
REPORT = RESULTS / "pcm-queue.json"
ORIGINS = {"minds": ("pt-PT", "en-US"), "coraa": ("coraa",)}
SIZES = {"pt-PT": 604, "en-US": 563, "coraa": 326}


def audit_cell(cell, size, wall):
    counts = cell["status"]
    require(
        cell["cases"] == size == sum(counts.values())
        and all(type(n) is int and n > 0 for n in counts.values())
        and set(counts) <= {"correct", "metadata", "presentation"},
        "Header outcomes",
    )
    correct = counts.get("correct", 0)
    t = cell["timings"]
    require(
        cell["accepted"] == size
        and cell["precision"] == correct / size
        and cell["coverage"] == 1.0
        and 0 < t["p50"] <= t["p95"] <= t["max"] <= 20
        and t["max"] <= t["seconds"] <= wall
        and t["loads"] == 0
        and 0 < t["peak_kib"] <= 1024**2
        and (
            abs(cell["per_correct_ms"] * correct - 1000 * t["seconds"]) <= 1e-4
            if correct
            else cell["per_correct_ms"] is None
        ),
        "Header costs and decisions",
    )


def audit(pin, report):
    wall = report["wall_seconds"]
    require(
        pin["protocol"] == LOCK == report["protocol"]
        and pin["engine"] == report["engine"]
        and pin["wheel"] == report["wheel"]
        and pin["sizes"] == SIZES
        and pin["queue_ms"] == 5000
        and pin["exclude_prefix"] == 8
        and report["excluded_from_evaluation"] == 24
        and 0 < wall <= pin["seconds"]
        and report["promotion"] is False
        and report["controls"]
        == {"revoked": 1493, "other_consumer": 1493, "excluded": 6, "cli": 12}
        and report["events"] == {"started": 2992, "worker": 2986, "server": 6},
        "Campaign scope",
    )
    operations = report["operations"]
    cells = report["evaluation"]
    require(
        set(operations) == set(SIZES)
        and set(cells) == {"minds14", "coraa"}
        and all(
            set(group) == {"pt", "en"}
            for group in [*operations.values(), *cells.values()]
        ),
        "Corpus or language",
    )
    for group, locales in ORIGINS.items():
        name = "minds14" if group == "minds" else group
        for lang, cell in cells[name].items():
            for loc in locales:
                audit_cell(operations[loc][lang], SIZES[loc], wall)
            n = sum(SIZES[k] for k in locales)
            audit_cell(cell, n - 8 * len(locales), len(locales) * wall)
            require(
                all(
                    num
                    <= sum(operations[k][lang]["status"].get(key, 0) for k in locales)
                    for key, num in cell["status"].items()
                )
                and cell["timings"]["seconds"]
                < sum(operations[k][lang]["timings"]["seconds"] for k in locales)
                and cell["timings"]["peak_kib"]
                <= max(operations[k][lang]["timings"]["peak_kib"] for k in locales),
                "Excluded subset",
            )


def records():
    pin, report = read(PLAN), read(REPORT)
    require(
        report["plan"]
        == digest(PLAN)
        == "be508a9ea2c5f9cbb4f1914b932ddf3dd8ce4994893656887329ceedaa47e0cb"
        and digest(REPORT)
        == "b5b734480355a55235c2559885fc877e030bbba9560ab24ef048df5824363b25"
        and report["scorer"] == digest(HERE / "pcm_score.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["initial_plan"] == digest(HERE / "pcm-plan.json")
        and digest(HERE / "archive/pcm_trial_initial.py.txt")
        == read(HERE / "pcm-plan.json")["helpers"]["pcm_trial.py"],
        "PCM provenance",
    )
    audit(pin, report)
    for group, locales in ORIGINS.items():
        origin = "minds14" if group == "minds" else group
        for lang, cell in sorted(report["evaluation"][origin].items()):
            n = cell["cases"]
            correct = cell["status"].get("correct", 0)
            t = cell["timings"]
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=pin["datasets"][group],
                    partition=seal(
                        [[pin["inputs"][loc] for loc in locales], pin["exclude_prefix"]]
                    ),
                    origin=origin,
                    split="evaluation",
                    capability="media_info",
                    language=lang,
                    domain="wave_headers",
                    difficulty="1",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="ask",
                    universe=sum(SIZES[loc] for loc in locales),
                    eligible=n,
                    budget=case_budget(pin["policy"], 20),
                ),
                engine=pin["engine"],
                evaluator=seal([report["scorer"], pin["helpers"]["pcm_reference.py"]]),
                evidence=digest(REPORT),
                preregistration=digest(PLAN),
                configuration="wave_info_queued",
                configuration_sha256=seal(
                    [pin["wheel"], pin["policy"], pin["queue_ms"], pin["prompts"][lang]]
                ),
                metric="correct_per_case",
                score=correct / n,
                direction="max",
                cases=n,
                decisions=Decisions(
                    accepted=n,
                    correct=correct,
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
